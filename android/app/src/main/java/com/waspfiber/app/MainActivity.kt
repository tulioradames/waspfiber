package com.waspfiber.app

import android.net.ConnectivityManager
import android.net.Network
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.listSaver
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.unit.dp
import androidx.compose.ui.platform.LocalContext
import kotlinx.coroutines.launch
import androidx.lifecycle.lifecycleScope
import org.osmdroid.config.Configuration
import org.osmdroid.util.GeoPoint
import java.io.File

/** As telas do app, em pilha (voltar = tirar a de cima). */
sealed interface Tela {
    data object Login : Tela
    data object Cidades : Tela
    /** baixar / atualizar o mapa de ruas pra usar sem internet */
    data object Mapas : Tela
    data class Mapa(val cidade: Cidade) : Tela
    /** item == null: equipamento novo (no ponto sugerido) */
    data class Equipamento(val cidade: Cidade, val item: ItemDiagrama?, val ponto: GeoPoint?,
                           /** M1.5: equipamento novo ja preso neste poste */
                           val poste: String = "") : Tela
    /** o diagrama de fusao do POP / CEO / CTO */
    data class Fusoes(val cidade: Cidade, val item: ItemDiagrama) : Tela
    /** M0.39: alterar o desenho de um tracado (KML) ou de um cabo entre locais */
    data class AlterarTracado(val cidade: Cidade, val tracado: Tracado) : Tela
    data class AlterarCabo(val cidade: Cidade, val item: ItemDiagrama, val cabo: CaboLigado) : Tela
}

/** M1.6: a pilha de telas como texto (JSON), pra voltar onde estava depois que o Android
 *  fecha o app em segundo plano. As telas de alterar tracado/rota nao sao guardadas: volta
 *  pro mapa de baixo delas. */
object PilhaSalva {
    private fun cidadeJson(c: Cidade) = org.json.JSONObject().put("id", c.id).put("nome", c.nome).put("uf", c.uf)
        .put("titulo", c.titulo).put("diagramas", c.diagramas).put("categoria", c.categoria)
    private fun cidadeDe(j: org.json.JSONObject) = Cidade(j.getString("id"), j.optString("nome"), j.optString("uf"),
        j.optString("titulo"), j.optInt("diagramas"), categoriaDe(j.optString("categoria")))

    /** o mesmo formato da lista do servidor (Api.itemDe le de volta) + o que o Postes.resolver preenche */
    fun itemJson(i: ItemDiagrama): org.json.JSONObject {
        val j = org.json.JSONObject().put("id", i.id).put("titulo", i.titulo).put("tipo", i.tipo)
            .put("endereco", i.endereco).put("equipamentos", i.equipamentos).put("fusoes", i.fusoes)
            .put("alterado_por", i.alteradoPor).put("modificado", i.modificado).put("versao", i.versao)
            .put("_pendente", i.pendente).put("observacao", i.observacao).put("observacao_por", i.observacaoPor)
            .put("observacao_em", i.observacaoEm).put("poste", i.poste).put("junto_de", i.juntoDe)
            .put("no_poste", org.json.JSONArray(i.noPoste)).put("no_local", org.json.JSONArray(i.noLocal))
            .put("imagens", org.json.JSONArray(i.imagens.map { it.json() }))
            .put("cabos", org.json.JSONArray(i.cabos.map {
                org.json.JSONObject().put("id", it.id).put("nome", it.nome).put("fibras", it.fibras).put("enlace", it.enlace) }))
        i.lat?.let { j.put("lat", it) }; i.lon?.let { j.put("lon", it) }
        return j
    }

    private fun lista(a: org.json.JSONArray?) = (0 until (a?.length() ?: 0)).map { a!!.optString(it) }

    fun itemDe(j: org.json.JSONObject): ItemDiagrama = Api.itemDe(j).copy(
        juntoDe = j.optString("junto_de"), noPoste = lista(j.optJSONArray("no_poste")), noLocal = lista(j.optJSONArray("no_local")))

    fun salvar(pilha: List<Tela>): String {
        val a = org.json.JSONArray()
        for (t in pilha) {
            val j = when (t) {
                Tela.Login -> org.json.JSONObject().put("t", "login")
                Tela.Cidades -> org.json.JSONObject().put("t", "cidades")
                Tela.Mapas -> org.json.JSONObject().put("t", "mapas")
                is Tela.Mapa -> org.json.JSONObject().put("t", "mapa").put("cidade", cidadeJson(t.cidade))
                is Tela.Equipamento -> org.json.JSONObject().put("t", "equipamento").put("cidade", cidadeJson(t.cidade))
                    .put("item", t.item?.let { itemJson(it) } ?: org.json.JSONObject.NULL).put("poste", t.poste)
                    .also { j -> t.ponto?.let { j.put("lat", it.latitude).put("lon", it.longitude) } }
                is Tela.Fusoes -> org.json.JSONObject().put("t", "fusoes").put("cidade", cidadeJson(t.cidade))
                    .put("item", itemJson(t.item))
                is Tela.AlterarTracado, is Tela.AlterarCabo -> null
            } ?: break
            a.put(j)
        }
        return a.toString()
    }

    /** null: texto estragado (comeca do inicio) */
    fun restaurar(texto: String): List<Tela>? = try {
        val a = org.json.JSONArray(texto)
        (0 until a.length()).map { k ->
            val j = a.getJSONObject(k)
            when (j.getString("t")) {
                "login" -> Tela.Login
                "cidades" -> Tela.Cidades
                "mapas" -> Tela.Mapas
                "mapa" -> Tela.Mapa(cidadeDe(j.getJSONObject("cidade")))
                "equipamento" -> Tela.Equipamento(cidadeDe(j.getJSONObject("cidade")),
                    j.optJSONObject("item")?.let { itemDe(it) },
                    if (j.has("lat") && j.has("lon")) GeoPoint(j.getDouble("lat"), j.getDouble("lon")) else null,
                    j.optString("poste"))
                "fusoes" -> Tela.Fusoes(cidadeDe(j.getJSONObject("cidade")), itemDe(j.getJSONObject("item")))
                else -> throw IllegalArgumentException(j.getString("t"))
            }
        }.takeIf { it.isNotEmpty() }
    } catch (e: Exception) { null }
}

val Cores = darkColorScheme(
    // M0.15: botoes em branco-gelo com texto grafite (o ciano saturado saiu)
    primary = Color(0xFFF1F5F9), onPrimary = Color(0xFF090B0E),
    primaryContainer = Color(0xFFF1F5F9), onPrimaryContainer = Color(0xFF090B0E),
    // M0.16: paleta do projeto visual - fundo #090B0E, paineis #101318,
    // cartoes #161B22, linhas #232A34
    secondaryContainer = Color(0xFF1D232C), onSecondaryContainer = Color(0xFFF1F5F9),
    tertiaryContainer = Color(0xFF1D232C), onTertiaryContainer = Color(0xFFF1F5F9),
    secondary = Color(0xFF5AD18A), onSecondary = Color(0xFF06210F),
    background = Color(0xFF090B0E), onBackground = Color(0xFFF1F5F9),
    surface = Color(0xFF101318), onSurface = Color(0xFFF1F5F9),
    surfaceVariant = Color(0xFF161B22), onSurfaceVariant = Color(0xFF8B95A1),
    surfaceContainer = Color(0xFF161B22), surfaceContainerHigh = Color(0xFF1D232C),
    surfaceContainerHighest = Color(0xFF232A34), surfaceContainerLow = Color(0xFF101318),
    outline = Color(0xFF232A34), outlineVariant = Color(0xFF3A4350), error = Color(0xFFE5736A),
)

val CoresSol = lightColorScheme(
    primary = Color(0xFF087F75), onPrimary = Color.White,
    primaryContainer = Color(0xFFD7EEE8), onPrimaryContainer = Color(0xFF134D45),
    secondary = Color(0xFF1F7A4D), onSecondary = Color.White,
    secondaryContainer = Color(0xFFE6F2EF), onSecondaryContainer = Color(0xFF202B2A),
    tertiaryContainer = Color(0xFFE6F2EF), onTertiaryContainer = Color(0xFF202B2A),
    background = Color(0xFFF3F5F5), onBackground = Color(0xFF202B2A),
    surface = Color.White, onSurface = Color(0xFF202B2A),
    surfaceVariant = Color(0xFFEDF1F0), onSurfaceVariant = Color(0xFF526562),
    surfaceContainerLow = Color(0xFFF8FAF9), surfaceContainer = Color(0xFFF3F5F5),
    surfaceContainerHigh = Color(0xFFE6F2EF), surfaceContainerHighest = Color(0xFFDFE6E3),
    outline = Color(0xFF718780), outlineVariant = Color(0xFFDFE6E3), error = Color(0xFFB42318),
)

val FormasWaspFiber = androidx.compose.material3.Shapes(
    extraSmall = androidx.compose.foundation.shape.RoundedCornerShape(4.dp),
    small = androidx.compose.foundation.shape.RoundedCornerShape(6.dp),
    medium = androidx.compose.foundation.shape.RoundedCornerShape(8.dp),
    large = androidx.compose.foundation.shape.RoundedCornerShape(10.dp),
    extraLarge = androidx.compose.foundation.shape.RoundedCornerShape(12.dp),
)
/** Liga/desliga o Modo Sol; fica guardado pro proximo uso. */
object Tema {
    var sol by mutableStateOf(false)
        private set

    fun carregar(ctx: android.content.Context) {
        sol = ctx.getSharedPreferences("waspfiber", android.content.Context.MODE_PRIVATE)
            .getBoolean("modo_sol", true)   // M0.21: Prancheta (claro) e o padrao
    }

    fun alternar(ctx: android.content.Context) {
        sol = !sol
        ctx.getSharedPreferences("waspfiber", android.content.Context.MODE_PRIVATE)
            .edit().putBoolean("modo_sol", sol).apply()
    }
}

class MainActivity : ComponentActivity() {
    /** M1.6: guardado pra tirar no onDestroy (antes ficava registrado pra sempre) */
    private var ouvinteRede: ConnectivityManager.NetworkCallback? = null

    override fun onDestroy() {
        ouvinteRede?.let {
            try { (getSystemService(CONNECTIVITY_SERVICE) as ConnectivityManager).unregisterNetworkCallback(it) }
            catch (_: IllegalArgumentException) { }
        }
        ouvinteRede = null
        MapaOffline.pararDeVigiar(this)
        super.onDestroy()
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        // mapa: identifica o app pro servidor de tiles e guarda o cache dentro do app
        Configuration.getInstance().apply {
            userAgentValue = "WaspFiber-Android/" + packageName
            osmdroidBasePath = File(filesDir, "osmdroid")
            osmdroidTileCache = File(cacheDir, "tiles")
        }
        // modo offline: quando a internet volta, manda o que ficou guardado no celular
        val ouvinte = object : ConnectivityManager.NetworkCallback() {
            override fun onAvailable(network: Network) {
                Repo.aoVoltarRede()
                // M0.33: abriu sem internet? confere a versao quando a rede voltar
                // M1.6: no escopo da Activity (cancela quando ela acaba) e com o contexto do app
                val app = applicationContext
                lifecycleScope.launch { Atualizacao.verificar(app) }
            }
        }
        (getSystemService(CONNECTIVITY_SERVICE) as ConnectivityManager).registerDefaultNetworkCallback(ouvinte)
        ouvinteRede = ouvinte
        // M0.13: com rede o mapa e online; sem rede, o mapa baixado
        MapaOffline.vigiarRede(this)
        // mapa offline: o desenhista de ruas do Mapsforge
        org.osmdroid.mapsforge.MapsForgeTileSource.createInstance(application)
        Tema.carregar(this)
        setContent {
            val esquema = if (Tema.sol) CoresSol else Cores
            // barra de status acompanha o tema (icones escuros no Modo Sol)
            androidx.compose.runtime.SideEffect {
                @Suppress("DEPRECATION")
                window.statusBarColor = esquema.surface.toArgb()
                @Suppress("DEPRECATION")
                window.navigationBarColor = esquema.surface.toArgb()
                androidx.core.view.WindowCompat.getInsetsController(window, window.decorView)
                    .apply {
                        isAppearanceLightStatusBars = Tema.sol
                        isAppearanceLightNavigationBars = Tema.sol
                    }
            }
            MaterialTheme(colorScheme = esquema,
                          shapes = FormasWaspFiber) { App() }
        }
    }
}

@Composable
fun App() {
    val ctx = LocalContext.current
    var sessao by remember { mutableStateOf(Preferencias.sessao(ctx)) }
    Api.token = sessao?.token
    if (Api.dispositivo == null) Api.dispositivo = Preferencias.dispositivo(ctx)
    // a copia local e a fila do modo offline sao por empresa
    remember(sessao?.empresa) { sessao?.let { Repo.iniciar(ctx, it.empresa); Repo.enviarDepois() } }
    // M1.6: rememberSaveable - depois da morte do processo volta pra mesma tela
    val pilha = rememberSaveable(saver = listSaver<androidx.compose.runtime.snapshots.SnapshotStateList<Tela>, String>(
        save = { listOf(PilhaSalva.salvar(it)) },
        restore = { guardado ->
            val telas = guardado.firstOrNull()?.let { PilhaSalva.restaurar(it) }
                ?.takeIf { sessao != null && it.first() != Tela.Login }
            mutableStateListOf<Tela>().apply { addAll(telas ?: listOf(if (sessao == null) Tela.Login else Tela.Cidades)) }
        })) {
        mutableStateListOf<Tela>(if (sessao == null) Tela.Login else Tela.Cidades)
    }
    var aviso by remember { mutableStateOf("") }

    fun ir(tela: Tela) = pilha.add(tela)
    fun voltar() { if (pilha.size > 1) pilha.removeAt(pilha.lastIndex) }
    fun sair(mensagem: String = "") {
        Preferencias.esquecerToken(ctx)
        Api.token = null
        sessao = null
        aviso = mensagem
        pilha.clear()
        pilha.add(Tela.Login)
    }
    /** erro do servidor: sessao vencida volta pro login */
    fun tratar(erro: ErroServidor): String {
        if (erro.status == 401) sair("Sua sessão terminou. Entre de novo.")
        return erro.message ?: "Erro"
    }

    BackHandler(enabled = pilha.size > 1) { voltar() }
    // M0.33: versao nova no servidor? (uma vez por abertura; sem internet, fica quieto)
    LaunchedEffect(Unit) { Atualizacao.verificar(ctx) }
    AvisoAtualizacao()
    // o mapa de ruas sem internet que ja esta no celular
    remember { MapaOffline.carregar(ctx) }

    // M0.11: com internet e sem o mapa no celular, so sai da tela de download com 100%
    var mapaObrigatorio by remember { mutableStateOf<MapaRemoto?>(null) }
    LaunchedEffect(sessao?.token) {
        mapaObrigatorio = null
        if (sessao != null) mapaObrigatorio = try {
            Api.mapas().firstOrNull { it.id !in MapaOffline.instalados }
        } catch (e: ErroServidor) { null }          // sem internet: entra e usa o que tiver
    }
    val obrigatorio = mapaObrigatorio
    if (obrigatorio != null && obrigatorio.id in MapaOffline.instalados) mapaObrigatorio = null
    if (obrigatorio != null && sessao != null && pilha.last() != Tela.Login) {
        TelaBaixarMapa(obrigatorio)
        return
    }

    // M1.6: cada nivel da pilha e uma composicao propria - Fusoes(A) -> Fusoes(B) nao
    // reaproveita o estado (rememberSaveable) de A, e voltar recarrega A do zero
    key(pilha.size) {
        when (val tela = pilha.last()) {
            Tela.Login -> TelaLogin(aviso) { nova ->
                Preferencias.guardar(ctx, nova)
                Preferencias.guardarDispositivo(ctx, Api.dispositivo)
                sessao = nova
                aviso = ""
                pilha.clear()
                pilha.add(Tela.Cidades)
            }
            Tela.Mapas -> TelaMapasOffline(aoVoltar = ::voltar, tratar = ::tratar)
            Tela.Cidades -> TelaCidades(sessao, aoAbrir = { ir(Tela.Mapa(it)) }, aoMapas = { ir(Tela.Mapas) },
                                        aoSair = { sair() }, tratar = ::tratar)
            is Tela.Mapa -> TelaMapa(tela.cidade, aoVoltar = ::voltar,
                                     aoEquipamento = { item, ponto -> ir(Tela.Equipamento(tela.cidade, item, ponto)) },
                                     aoFusoes = { ir(Tela.Fusoes(tela.cidade, it)) },
                                     aoAlterarTracado = { ir(Tela.AlterarTracado(tela.cidade, it)) },
                                     aoAlterarCabo = { item, cabo -> ir(Tela.AlterarCabo(tela.cidade, item, cabo)) },
                                     aoNovoNoPoste = { p ->
                                         ir(Tela.Equipamento(tela.cidade, null,
                                                             if (p.lat != null && p.lon != null) GeoPoint(p.lat, p.lon) else null, p.id))
                                     },
                                     tratar = ::tratar)
            is Tela.AlterarTracado -> TelaAlterarTracado(tela.cidade, tela.tracado, aoVoltar = ::voltar, tratar = ::tratar)
            is Tela.AlterarCabo -> TelaAlterarRotaCabo(tela.cidade, tela.item, tela.cabo, aoVoltar = ::voltar,
                                                       tratar = ::tratar)
            is Tela.Equipamento -> TelaEquipamento(tela.cidade, tela.item, tela.ponto,
                                                   posteInicial = tela.poste,
                                                   aoVoltar = ::voltar,
                                                   aoFusoes = { ir(Tela.Fusoes(tela.cidade, it)) },
                                                   tratar = ::tratar)
            is Tela.Fusoes -> TelaFusoes(tela.cidade, tela.item, aoVoltar = ::voltar,
                                         aoAbrirOutro = { ir(Tela.Fusoes(tela.cidade, it)) }, tratar = ::tratar)
        }
    }
}
