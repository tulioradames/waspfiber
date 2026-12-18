package com.waspfiber.app

import android.graphics.Bitmap
import android.graphics.Point
import android.os.SystemClock
import android.view.View
import android.widget.Toast
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.view.doOnLayout
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.repeatOnLifecycle
import com.google.android.gms.common.ConnectionResult
import com.google.android.gms.common.GoogleApiAvailability
import kotlinx.coroutines.delay
import org.osmdroid.util.GeoPoint

/** As coordenadas e ações pertencem ao WaspFiber. Cada tela monta somente um mapa. */
internal class PinoMapa(
    val id: String, val ponto: GeoPoint, val icone: Bitmap,
    val titulo: String = "", val nivel: Int = 1, val angulo: Float = 0f,
    val aoArrastar: ArrasteMapa? = null, val aoTocar: () -> Unit = {}
)

internal class ArrasteMapa(
    val iniciar: () -> Unit, val mover: (GeoPoint) -> Unit, val terminar: (GeoPoint) -> Unit
)

internal class LinhaMapa(
    val pontos: List<GeoPoint>, val cor: Int, val largura: Float, val aoTocar: (() -> Unit)? = null
)

internal data class VistaMapa(val centro: GeoPoint, val zoom: Double)
internal typealias ProjecaoMapa = (GeoPoint) -> Point

internal interface BaseMapa {
    val view: View
    fun vista(): VistaMapa
    fun mover(vista: VistaMapa, animar: Boolean)
    fun enquadrar(pontos: List<GeoPoint>, margem: Float)
    fun projecao(): ProjecaoMapa
    fun pinos(pinos: List<PinoMapa>)
    fun linhas(linhas: List<LinhaMapa>)
    fun posicao(pino: PinoMapa?)
    fun moverLinha(pontos: List<GeoPoint>)
    fun estilo(fonte: String, claro: Boolean)
    fun ciclo(evento: Lifecycle.Event)
}

/** Sobrevive à troca de rede e ao carregamento assíncrono do SDK. */
internal class MapaCampo {
    private var base: BaseMapa? = null
    private var ultima = VistaMapa(GeoPoint(-7.2, -36.5), 5.0)
    private var pendente: ((BaseMapa) -> Unit)? = null
    var google by mutableStateOf(false)
    var tentativa by mutableIntStateOf(0)
        private set
    fun tentarGoogle() {
        tentarNovamenteEm = 0L
        tentativa++
    }
    var aoTocar: (GeoPoint) -> Unit = {}
    val centro get() = base?.vista()?.centro
    fun projecao() = checkNotNull(base).projecao()
    var pinos: List<PinoMapa> = emptyList()
        set(valor) { field = valor; base?.pinos(valor) }
    var linhas: List<LinhaMapa> = emptyList()
        set(valor) { field = valor; base?.linhas(valor) }
    var posicao: PinoMapa? = null
        set(valor) { field = valor; base?.posicao(valor) }
    fun moverLinha(pontos: List<GeoPoint>) { base?.moverLinha(pontos) }

    fun conectar(nova: BaseMapa) {
        base = nova
        nova.linhas(linhas)
        nova.pinos(pinos)
        nova.posicao(posicao)
        pendente?.invoke(nova) ?: nova.mover(ultima, false)
        pendente = null
    }

    fun desconectar() {
        base?.let { ultima = it.vista() }
        base = null
    }

    fun localizar(ponto: GeoPoint, zoom: Double = 17.0, animar: Boolean = true) {
        val atual = base
        ultima = VistaMapa(ponto, if (animar) maxOf(atual?.vista()?.zoom ?: ultima.zoom, zoom) else zoom)
        pendente = null
        atual?.mover(ultima, animar)
    }

    fun enquadrar(pontos: List<GeoPoint>, zoom: Double = 17.0, margem: Float = 0.14f) {
        if (pontos.isEmpty()) return
        val p = pontos.first()
        if (pontos.all { kotlin.math.abs(it.latitude - p.latitude) < 1e-5 &&
                         kotlin.math.abs(it.longitude - p.longitude) < 1e-5 }) {
            localizar(p, zoom, false)
        } else {
            val atual = base
            if (atual == null) pendente = { it.enquadrar(pontos, margem) }
            else atual.enquadrar(pontos, margem)
        }
    }
}

// Não insistir a cada tela se o Google não autorizou ou não conseguiu carregar o mapa.
private var tentarNovamenteEm = 0L
internal fun usarGoogle(rede: Boolean, configurado: Boolean, servicos: Boolean, emEspera: Boolean) =
    rede && configurado && servicos && !emEspera

@Composable
internal fun MostrarMapa(mapa: MapaCampo, fonte: String, modifier: Modifier, aoTocar: (GeoPoint) -> Unit) {
    val ctx = LocalContext.current
    val dono = LocalLifecycleOwner.current
    val rede = MapaOffline.comRede
    val disponivel = remember(rede) {
        rede && BuildConfig.MAPS_CONFIGURADO &&
            GoogleApiAvailability.getInstance().isGooglePlayServicesAvailable(ctx) == ConnectionResult.SUCCESS
    }
    var falhou by remember(rede, mapa.tentativa) { mutableStateOf(SystemClock.elapsedRealtime() < tentarNovamenteEm) }
    val google = usarGoogle(rede, BuildConfig.MAPS_CONFIGURADO, disponivel, falhou)
    val claro = Tema.sol
    val baixado = MapaOffline.usandoBaixado(ctx)
    SideEffect { mapa.aoTocar = aoTocar; mapa.google = google }
    Box(modifier.clipToBounds()) {
        key(google, dono) {
            var carregado by remember { mutableStateOf(false) }
            var base by remember { mutableStateOf<BaseMapa?>(null) }
            fun indisponivel() {
                if (!falhou) {
                    tentarNovamenteEm = SystemClock.elapsedRealtime() + 300_000L
                    falhou = true
                    Toast.makeText(ctx, "Google Maps indisponível. Usando o mapa de reserva.", Toast.LENGTH_SHORT).show()
                }
            }
            DisposableEffect(Unit) {
                var vigente = true
                val motor = if (google) {
                    try {
                        MapaGoogle(ctx, fonte, claro, { mapa.aoTocar(it) }, { if (vigente) carregado = true })
                    } catch (_: RuntimeException) {
                        indisponivel()
                        null
                    }
                } else MapaLocal(ctx, fonte) { mapa.aoTocar(it) }
                base = motor
                val obs = LifecycleEventObserver { _, ev -> motor?.ciclo(ev) }
                dono.lifecycle.addObserver(obs)
                fun pronto() {
                    motor?.view?.doOnLayout { if (vigente) mapa.conectar(motor) }
                }
                if (motor is MapaGoogle) motor.iniciar { if (vigente) pronto() } else pronto()
                onDispose {
                    vigente = false
                    dono.lifecycle.removeObserver(obs)
                    mapa.desconectar()
                    motor?.ciclo(Lifecycle.Event.ON_DESTROY)
                }
            }
            // getMapAsync também é chamado com uma chave recusada. Só considerar
            // o mapa pronto quando o SDK confirmar que carregou as imagens.
            LaunchedEffect(carregado, fonte) {
                if (google && !carregado) dono.lifecycle.repeatOnLifecycle(Lifecycle.State.RESUMED) {
                    // A confirmação só chega quando inclusive os blocos das bordas
                    // terminaram de baixar. No satélite há mais imagens por tela.
                    delay(if (fonte == "satelite") 45_000L else 25_000L)
                    if (!carregado) indisponivel()
                }
            }
            val motor = base
            if (motor != null) {
                AndroidView(factory = { motor.view }, modifier = Modifier.fillMaxSize())
                LaunchedEffect(motor, fonte, claro, rede, baixado) { motor.estilo(fonte, claro) }
            }
        }
        if (!rede && !baixado) Text(
            "Sem conexão e sem mapa de ruas baixado",
            style = MaterialTheme.typography.labelMedium,
            color = MaterialTheme.colorScheme.onSurface,
            modifier = Modifier.align(Alignment.TopCenter).padding(top = 8.dp)
                .background(MaterialTheme.colorScheme.surface, MaterialTheme.shapes.small)
                .padding(horizontal = 10.dp, vertical = 6.dp)
        )
        if (!google) Text(
            if (fonte == "satelite" && !baixado) "Imagens © Esri, Maxar, Earthstar Geographics"
            else "© OpenStreetMap",
            fontSize = 10.sp, lineHeight = 14.sp, color = MaterialTheme.colorScheme.onSurface,
            modifier = Modifier.align(Alignment.BottomStart)
                .background(MaterialTheme.colorScheme.surface.copy(alpha = 0.92f))
                .padding(horizontal = 6.dp, vertical = 2.dp)
        )
    }
}
