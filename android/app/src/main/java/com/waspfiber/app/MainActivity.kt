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
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.unit.dp
import androidx.compose.ui.platform.LocalContext
import kotlinx.coroutines.launch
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
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        // mapa: identifica o app pro servidor de tiles e guarda o cache dentro do app
        Configuration.getInstance().apply {
            userAgentValue = "WaspFiber-Android/" + packageName
            osmdroidBasePath = File(filesDir, "osmdroid")
            osmdroidTileCache = File(cacheDir, "tiles")
        }
        // modo offline: quando a internet volta, manda o que ficou guardado no celular
        (getSystemService(CONNECTIVITY_SERVICE) as ConnectivityManager)
            .registerDefaultNetworkCallback(object : ConnectivityManager.NetworkCallback() {
                override fun onAvailable(network: Network) {
                    Repo.aoVoltarRede()
                    // M0.33: abriu sem internet? confere a versao quando a rede voltar
                    kotlinx.coroutines.CoroutineScope(kotlinx.coroutines.Dispatchers.Main).launch {
                        Atualizacao.verificar(this@MainActivity)
                    }
                }
            })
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
    val pilha = remember {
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
