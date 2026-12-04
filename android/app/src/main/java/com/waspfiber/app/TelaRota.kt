package com.waspfiber.app

import android.graphics.drawable.BitmapDrawable
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import org.osmdroid.events.MapEventsReceiver
import org.osmdroid.util.BoundingBox
import org.osmdroid.util.GeoPoint
import org.osmdroid.views.CustomZoomButtonsController
import org.osmdroid.views.MapView
import org.osmdroid.views.overlay.MapEventsOverlay
import org.osmdroid.views.overlay.Marker
import org.osmdroid.views.overlay.Polyline

val COR_CABO = 0xFF4DD0E1.toInt()

/** Tracar por onde o cabo passa: comeca no local de origem, cada toque no
 *  mapa e um poste/esquina, e termina no local de destino. Calcula a metragem. */
@Composable
fun TelaRota(origem: Pair<Double, Double>, tipoOrigem: String, nomeOrigem: String,
             destino: Pair<Double, Double>, tipoDestino: String, nomeDestino: String,
             inicial: List<Pair<Double, Double>>,
             aoConcluir: (List<Pair<Double, Double>>, Double) -> Unit, aoCancelar: () -> Unit) {
    val ctx = LocalContext.current
    // so os pontos do meio; origem e destino ficam fixos
    val meio = remember {
        mutableStateListOf<Pair<Double, Double>>().apply {
            if (inicial.size > 2) addAll(inicial.subList(1, inicial.size - 1))
        }
    }
    val fonte = remember { Preferencias.fonteMapa(ctx) }
    val mapa = remember {
        MapView(ctx).apply {
            setMultiTouchControls(true)
            zoomController.setVisibility(CustomZoomButtonsController.Visibility.NEVER)
            MapaOffline.aplicar(this, ctx, fonte)
            overlays.add(MapEventsOverlay(object : MapEventsReceiver {
                override fun singleTapConfirmedHelper(p: GeoPoint?): Boolean {
                    p?.let { meio.add(it.latitude to it.longitude) }; return true
                }
                override fun longPressHelper(p: GeoPoint?): Boolean = false
            }))
        }
    }
    DisposableEffect(Unit) { mapa.onResume(); onDispose { mapa.onPause(); mapa.onDetach() } }
    LaunchedEffect(MapaOffline.comRede, Tema.sol) { MapaOffline.aplicar(mapa, ctx, fonte) }
    BackHandler { if (meio.isNotEmpty()) meio.removeAt(meio.lastIndex) else aoCancelar() }

    val todos = listOf(origem) + meio + listOf(destino)
    val metros = Enlaces.distancia(todos)

    LaunchedEffect(meio.size) {
        mapa.overlays.removeAll { it is Marker || it is Polyline }
        mapa.overlays.add(Polyline(mapa).apply {
            setPoints(todos.map { GeoPoint(it.first, it.second) })
            outlinePaint.color = COR_CABO
            outlinePaint.strokeWidth = 9f
        })
        meio.forEachIndexed { i, (la, lo) ->
            mapa.overlays.add(Marker(mapa).apply {
                position = GeoPoint(la, lo)
                setAnchor(Marker.ANCHOR_CENTER, Marker.ANCHOR_CENTER)
                icon = BitmapDrawable(ctx.resources, Tipos.ponto(ctx))
                title = "Ponto ${i + 1}"
                setOnMarkerClickListener { _, _ -> true }
            })
        }
        for ((p, t) in listOf(origem to tipoOrigem, destino to tipoDestino)) {
            mapa.overlays.add(Marker(mapa).apply {
                position = GeoPoint(p.first, p.second)
                setAnchor(Marker.ANCHOR_CENTER, Marker.ANCHOR_CENTER)
                icon = BitmapDrawable(ctx.resources, Tipos.marcador(ctx, t, false))
                setOnMarkerClickListener { _, _ -> true }
            })
        }
        mapa.invalidate()
    }
    LaunchedEffect(Unit) {
        mapa.post {
            val caixa = BoundingBox.fromGeoPoints(todos.map { GeoPoint(it.first, it.second) })
            if (caixa.latitudeSpan < 1e-5 && caixa.longitudeSpanWithDateLine < 1e-5) {
                mapa.controller.setZoom(18.0); mapa.controller.setCenter(GeoPoint(origem.first, origem.second))
            } else mapa.zoomToBoundingBox(caixa.increaseByScale(1.5f), false, 80)
        }
    }

    Box(Modifier.fillMaxSize()) {
        AndroidView(factory = { mapa }, modifier = Modifier.fillMaxSize())
        Card(Modifier.align(Alignment.TopCenter).statusBarsPadding().padding(10.dp).fillMaxWidth(),
             colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
            Column(Modifier.padding(12.dp)) {
                Text("$nomeOrigem  →  $nomeDestino", fontSize = 15.sp)
                Text("Toque nos postes / esquinas por onde o cabo passa, na ordem.",
                     fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
        Card(Modifier.align(Alignment.BottomCenter).navigationBarsPadding().padding(10.dp).fillMaxWidth(),
             colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
            Column(Modifier.padding(14.dp)) {
                Text(formatarMetros(metros) + "  •  ${quantos(meio.size, "ponto")}", fontSize = 18.sp)
                Text("Perda do cabo: %.2f dB".format(java.util.Locale.US, Enlaces.perda(metros)).replace(".", ","),
                     fontSize = 12.sp, color = Color(0xFF8B98A4))
                Spacer(Modifier.height(10.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedButton(onClick = { if (meio.isNotEmpty()) meio.removeAt(meio.lastIndex) },
                                   enabled = meio.isNotEmpty(), modifier = Modifier.weight(1f)) { Text("Desfazer") }
                    OutlinedButton(onClick = aoCancelar, modifier = Modifier.weight(1f)) { Text("Cancelar") }
                    Button(onClick = { aoConcluir(todos, metros) }, modifier = Modifier.weight(1f)) { Text("Concluir") }
                }
            }
        }
    }
}

fun formatarMetros(m: Double) =
    if (m >= 1000) "%.2f km".format(java.util.Locale.US, m / 1000).replace(".", ",") else "%.0f m".format(java.util.Locale.US, m)
