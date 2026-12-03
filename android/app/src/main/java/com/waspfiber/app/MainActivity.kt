package com.waspfiber.app

import android.net.ConnectivityManager
import android.net.Network
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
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
    data class Equipamento(val cidade: Cidade, val item: ItemDiagrama?, val ponto: GeoPoint?) : Tela
    /** o diagrama de fusao do POP / CEO / CTO */
    data class Fusoes(val cidade: Cidade, val item: ItemDiagrama) : Tela
}

val Cores = darkColorScheme(
    // M0.15: botoes em branco-gelo com texto grafite (o ciano saturado saiu)
    primary = Color(0xFFF1F5F9), onPrimary = Color(0xFF090B0E),
    primaryContainer = Color(0xFFF1F5F9), onPrimaryContainer = Color(0xFF090B0E),
    secondaryContainer = Color(0xFF262E37), onSecondaryContainer = Color(0xFFEEF1F4),
    tertiaryContainer = Color(0xFF262E37), onTertiaryContainer = Color(0xFFEEF1F4),
    secondary = Color(0xFF5AD18A), onSecondary = Color(0xFF06210F),
    background = Color(0xFF0E1115), onBackground = Color(0xFFEEF1F4),
    surface = Color(0xFF161A1F), onSurface = Color(0xFFEEF1F4),
    surfaceVariant = Color(0xFF1E242B), onSurfaceVariant = Color(0xFF8B98A4),
    surfaceContainer = Color(0xFF1E242B), surfaceContainerHigh = Color(0xFF262E37),
    outline = Color(0xFF2A323B), error = Color(0xFFE5736A),
)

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
                override fun onAvailable(network: Network) { Repo.enviarDepois() }
            })
        // M0.13: com rede o mapa e online; sem rede, o mapa baixado
        MapaOffline.vigiarRede(this)
        // mapa offline: o desenhista de ruas do Mapsforge
        org.osmdroid.mapsforge.MapsForgeTileSource.createInstance(application)
        setContent { MaterialTheme(colorScheme = Cores) { App() } }
    }
}

@Composable
fun App() {
    val ctx = LocalContext.current
    var sessao by remember { mutableStateOf(Preferencias.sessao(ctx)) }
    Api.token = sessao?.token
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
                                 tratar = ::tratar)
        is Tela.Equipamento -> TelaEquipamento(tela.cidade, tela.item, tela.ponto,
                                               aoVoltar = ::voltar,
                                               aoFusoes = { ir(Tela.Fusoes(tela.cidade, it)) },
                                               tratar = ::tratar)
        is Tela.Fusoes -> TelaFusoes(tela.cidade, tela.item, aoVoltar = ::voltar,
                                     aoAbrirOutro = { ir(Tela.Fusoes(tela.cidade, it)) }, tratar = ::tratar)
    }
}
