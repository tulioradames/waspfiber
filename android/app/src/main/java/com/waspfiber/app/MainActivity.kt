package com.waspfiber.app

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.net.ConnectivityManager
import android.net.Network
import android.os.Build
import android.os.Bundle
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.LaunchedEffect
import androidx.core.content.ContextCompat
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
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
    primary = Color(0xFF4DD0E1), onPrimary = Color(0xFF0B2529),
    primaryContainer = Color(0xFF4DD0E1), onPrimaryContainer = Color(0xFF0B2529),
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
        // mapa offline: o desenhista de ruas do Mapsforge
        org.osmdroid.mapsforge.MapsForgeTileSource.createInstance(application)
        Campo.criarCanal(this)
        abrirDaNotificacao(intent)
        setContent { MaterialTheme(colorScheme = Cores) { App() } }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        abrirDaNotificacao(intent)
    }

    /** tocou na notificacao "Nova cidade pra documentar": abre a cidade */
    private fun abrirDaNotificacao(intent: Intent?) {
        intent?.getStringExtra(Campo.EXTRA_CIDADE)?.let { AbrirCidade.id = it }
        intent?.removeExtra(Campo.EXTRA_CIDADE)
    }
}

/** cidade pedida pela notificacao, ate a tela abrir */
object AbrirCidade { var id by mutableStateOf<String?>(null) }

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
        Campo.parar(ctx)
        Preferencias.esquecerToken(ctx)
        Api.token = null
        sessao = null
        aviso = mensagem
        pilha.clear()
        pilha.add(Tela.Login)
    }
    /** erro do servidor: sessao vencida volta pro login */
    fun tratar(erro: ErroServidor): String {
        if (erro.status == 401) sair("Sua sessao terminou. Entre de novo.")
        return erro.message ?: "Erro"
    }

    BackHandler(enabled = pilha.size > 1) { voltar() }
    // M0.10: o celular confere sozinho se o administrador colocou o tecnico numa cidade nova
    val pedirAviso = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { }
    LaunchedEffect(sessao?.token) {
        if (sessao == null) return@LaunchedEffect
        if (Build.VERSION.SDK_INT >= 33 && ContextCompat.checkSelfPermission(
                ctx, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED)
            pedirAviso.launch(Manifest.permission.POST_NOTIFICATIONS)
        Campo.agendar(ctx)
    }
    LaunchedEffect(AbrirCidade.id, sessao?.token) {
        val id = AbrirCidade.id ?: return@LaunchedEffect
        if (sessao == null) return@LaunchedEffect
        val c = try { Repo.cidades().firstOrNull { it.id == id } } catch (e: ErroServidor) { null }
        AbrirCidade.id = null
        if (c != null) {
            pilha.clear(); pilha.add(Tela.Cidades); pilha.add(Tela.Mapa(c))
        }
    }
    // o mapa de ruas sem internet que ja esta no celular
    remember { MapaOffline.carregar(ctx) }

    when (val tela = pilha.last()) {
        Tela.Login -> TelaLogin(aviso) { nova ->
            Preferencias.guardar(ctx, nova)
            sessao = nova
            aviso = ""
            pilha.clear()
            pilha.add(Tela.Cidades)
        }
        Tela.Mapas -> TelaMapasOffline(sessao, aoVoltar = ::voltar, tratar = ::tratar)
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
