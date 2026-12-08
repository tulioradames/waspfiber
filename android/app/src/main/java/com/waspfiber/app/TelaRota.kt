package com.waspfiber.app

import android.graphics.Bitmap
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
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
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

/** M0.39: ponto do trecho mais perto do toque, em pixels: indice i do trecho
 *  pontos[i]-pontos[i+1], ou -1 se nenhum estiver a menos de `raio` pixels. */
fun trechoPerto(mapa: MapView, pontos: List<Pair<Double, Double>>, toque: GeoPoint, raio: Float): Int {
    val proj = mapa.projection
    val t = proj.toPixels(toque, null)
    var melhor = -1
    var dist: Double = (raio * raio).toDouble()
    for (i in 0 until pontos.size - 1) {
        val a = proj.toPixels(GeoPoint(pontos[i].first, pontos[i].second), null)
        val b = proj.toPixels(GeoPoint(pontos[i + 1].first, pontos[i + 1].second), null)
        val dx: Double = (b.x - a.x).toDouble()
        val dy: Double = (b.y - a.y).toDouble()
        val comp: Double = dx * dx + dy * dy
        var f: Double = if (comp == 0.0) 0.0 else ((t.x - a.x) * dx + (t.y - a.y) * dy) / comp
        f = f.coerceIn(0.0, 1.0)
        val ex: Double = a.x + f * dx - t.x
        val ey: Double = a.y + f * dy - t.y
        val d: Double = ex * ex + ey * ey
        if (d <= dist) { melhor = i; dist = d }
    }
    return melhor
}

/** Tracar por onde o cabo passa: comeca no local de origem, cada toque no
 *  mapa e um poste/esquina, e termina no local de destino. Calcula a metragem.
 *  M0.39: tambem altera um tracado pronto - segurar e arrastar um ponto move,
 *  tocar na linha poe um ponto no meio, tocar num ponto deixa tira-lo.
 *  Sem origem/destino (tracado do KML) todos os pontos se mexem. */
@Composable
fun TelaRota(origem: Pair<Double, Double>?, tipoOrigem: String, nomeOrigem: String,
             destino: Pair<Double, Double>?, tipoDestino: String, nomeDestino: String,
             inicial: List<Pair<Double, Double>>,
             aoConcluir: (List<Pair<Double, Double>>, Double) -> Unit, aoCancelar: () -> Unit,
             titulo: String = "", cor: Int = COR_CABO, outros: List<ItemDiagrama> = emptyList()) {
    val ctx = LocalContext.current
    val densidade: Float = ctx.resources.displayMetrics.density
    val fixo: Boolean = origem != null && destino != null
    // com origem/destino, so os pontos do meio; sem, todos
    val meio = remember {
        mutableStateListOf<Pair<Double, Double>>().apply {
            if (!fixo) addAll(inicial)
            else if (inicial.size > 2) addAll(inicial.subList(1, inicial.size - 1))
        }
    }
    val historico = remember { ArrayList<List<Pair<Double, Double>>>() }
    var rev by remember { mutableIntStateOf(0) }
    var escolhido by remember { mutableIntStateOf(-1) }      // indice em meio
    val editando: Boolean = remember { meio.isNotEmpty() }

    fun todos(): List<Pair<Double, Double>> {
        val r = ArrayList<Pair<Double, Double>>()
        if (origem != null && destino != null) { r.add(origem); r.addAll(meio); r.add(destino) }
        else r.addAll(meio)
        return r
    }
    fun guardar() {
        historico.add(ArrayList(meio))
        if (historico.size > 200) historico.removeAt(0)
    }
    fun desfazer() {
        if (historico.isEmpty()) return
        val volta: List<Pair<Double, Double>> = historico.removeAt(historico.lastIndex)
        meio.clear(); meio.addAll(volta)
        escolhido = -1; rev++
    }
    /** toque no mapa: perto da linha poe um ponto no meio; longe, continua a linha */
    fun tocar(p: GeoPoint, mv: MapView) {
        val pts = todos()
        val i: Int = trechoPerto(mv, pts, p, 22f * densidade)
        guardar()
        val novo: Pair<Double, Double> = p.latitude to p.longitude
        if (i >= 0) {
            val j: Int = if (fixo) i else i + 1
            meio.add(j.coerceIn(0, meio.size), novo)
        } else meio.add(novo)
        escolhido = -1; rev++
    }

    val fonte = remember { Preferencias.fonteMapa(ctx) }
    val mapa = remember {
        MapView(ctx).apply {
            setMultiTouchControls(true)
            zoomController.setVisibility(CustomZoomButtonsController.Visibility.NEVER)
            MapaOffline.aplicar(this, ctx, fonte)
            val mv: MapView = this
            overlays.add(MapEventsOverlay(object : MapEventsReceiver {
                override fun singleTapConfirmedHelper(p: GeoPoint?): Boolean {
                    if (p == null) return true
                    if (escolhido >= 0) { escolhido = -1; return true }
                    tocar(p, mv); return true
                }
                override fun longPressHelper(p: GeoPoint?): Boolean = false
            }))
        }
    }
    DisposableEffect(Unit) { mapa.onResume(); onDispose { mapa.onPause(); mapa.onDetach() } }
    LaunchedEffect(MapaOffline.comRede, Tema.sol) { MapaOffline.aplicar(mapa, ctx, fonte) }
    BackHandler {
        when {
            escolhido >= 0 -> escolhido = -1
            historico.isNotEmpty() -> desfazer()
            else -> aoCancelar()
        }
    }

    val r0 = rev        // recompõe a barra quando mexe
    val agora = todos()
    val metros: Double = if (agora.size >= 2) Enlaces.distancia(agora) else 0.0

    LaunchedEffect(rev, escolhido, outros) {
        mapa.overlays.removeAll { it is Marker || it is Polyline }
        // os outros locais da cidade, de referencia (tocar num poe o ponto ali)
        for (it0 in outros) {
            val la = it0.lat ?: continue
            val lo = it0.lon ?: continue
            mapa.overlays.add(Marker(mapa).apply {
                position = GeoPoint(la, lo)
                setAnchor(Marker.ANCHOR_CENTER, Marker.ANCHOR_CENTER)
                icon = BitmapDrawable(ctx.resources, Tipos.marcador(ctx, it0.tipo, false))
                setOnMarkerClickListener { m, mv -> tocar(m.position, mv); true }
            })
        }
        val pts = todos()
        val linha = Polyline(mapa)
        linha.setPoints(pts.map { GeoPoint(it.first, it.second) })
        linha.outlinePaint.color = cor
        linha.outlinePaint.strokeWidth = 9f
        linha.setOnClickListener { _, mv, pos -> if (escolhido >= 0) escolhido = -1 else tocar(pos, mv); true }
        mapa.overlays.add(linha)
        if (origem != null && destino != null) {
            for ((p, t) in listOf(origem to tipoOrigem, destino to tipoDestino)) {
                mapa.overlays.add(Marker(mapa).apply {
                    position = GeoPoint(p.first, p.second)
                    setAnchor(Marker.ANCHOR_CENTER, Marker.ANCHOR_CENTER)
                    icon = BitmapDrawable(ctx.resources, Tipos.marcador(ctx, t, false))
                    setOnMarkerClickListener { _, _ -> true }
                })
            }
        }
        val normal: Bitmap = Tipos.ponto(ctx)
        val grande: Bitmap = Bitmap.createScaledBitmap(normal, normal.width * 2, normal.height * 2, true)
        for (i in 0 until meio.size) {
            val idx = i
            mapa.overlays.add(Marker(mapa).apply {
                position = GeoPoint(meio[idx].first, meio[idx].second)
                setAnchor(Marker.ANCHOR_CENTER, Marker.ANCHOR_CENTER)
                icon = BitmapDrawable(ctx.resources, if (idx == escolhido) grande else normal)
                title = "Ponto ${idx + 1}"
                isDraggable = true
                setOnMarkerClickListener { _, _ -> escolhido = if (escolhido == idx) -1 else idx; true }
                setOnMarkerDragListener(object : Marker.OnMarkerDragListener {
                    override fun onMarkerDragStart(m: Marker) { guardar() }
                    override fun onMarkerDrag(m: Marker) {
                        val novos = ArrayList<GeoPoint>()
                        val base = todos()
                        val k: Int = if (fixo) idx + 1 else idx
                        for (j in base.indices) novos.add(if (j == k) m.position else GeoPoint(base[j].first, base[j].second))
                        linha.setPoints(novos)
                        mapa.invalidate()
                    }
                    override fun onMarkerDragEnd(m: Marker) {
                        meio[idx] = m.position.latitude to m.position.longitude
                        escolhido = -1; rev++
                    }
                })
            })
        }
        mapa.invalidate()
    }
    LaunchedEffect(Unit) {
        mapa.post {
            val pts = todos()
            if (pts.isEmpty()) return@post
            val caixa = BoundingBox.fromGeoPoints(pts.map { GeoPoint(it.first, it.second) })
            if (pts.size < 2 || (caixa.latitudeSpan < 1e-5 && caixa.longitudeSpanWithDateLine < 1e-5)) {
                mapa.controller.setZoom(18.0); mapa.controller.setCenter(GeoPoint(pts[0].first, pts[0].second))
            } else mapa.zoomToBoundingBox(caixa.increaseByScale(1.5f), false, 80)
        }
    }

    Box(Modifier.fillMaxSize()) {
        AndroidView(factory = { mapa }, modifier = Modifier.fillMaxSize())
        Card(Modifier.align(Alignment.TopCenter).statusBarsPadding().padding(10.dp).fillMaxWidth(),
             colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
            Column(Modifier.padding(12.dp)) {
                Text(titulo.ifEmpty { "$nomeOrigem  →  $nomeDestino" }, fontSize = 15.sp)
                val dica: String = if (editando || !fixo)
                    "Segure e arraste um ponto para mover. Toque na linha para pôr um ponto no meio, " +
                    "fora dela para continuar. Toque num ponto para tirar."
                else "Toque nos postes / esquinas por onde o cabo passa, na ordem."
                Text(dica, fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
        Card(Modifier.align(Alignment.BottomCenter).navigationBarsPadding().padding(10.dp).fillMaxWidth(),
             colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
            Column(Modifier.padding(14.dp)) {
                val qtd: Int = if (fixo) meio.size else agora.size
                Text(formatarMetros(metros) + "  •  ${quantos(qtd, "ponto")}", fontSize = 18.sp)
                if (fixo) Text("Perda do cabo: %.2f dB".format(java.util.Locale.US, Enlaces.perda(metros)).replace(".", ","),
                               fontSize = 12.sp, color = Color(0xFF8B98A4))
                if (escolhido in meio.indices) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text("Ponto ${escolhido + 1}", fontSize = 14.sp, modifier = Modifier.weight(1f))
                        TextButton(onClick = {
                            guardar(); meio.removeAt(escolhido); escolhido = -1; rev++
                        }) { Text("Tirar ponto") }
                    }
                }
                Spacer(Modifier.height(10.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedButton(onClick = { desfazer() }, enabled = r0 >= 0 && historico.isNotEmpty(),
                                   modifier = Modifier.weight(1f)) { Text("Desfazer") }
                    OutlinedButton(onClick = aoCancelar, modifier = Modifier.weight(1f)) { Text("Cancelar") }
                    Button(onClick = { val t = todos(); aoConcluir(t, Enlaces.distancia(t)) },
                           enabled = agora.size >= 2, modifier = Modifier.weight(1f)) { Text("Concluir") }
                }
            }
        }
    }
}

fun formatarMetros(m: Double) =
    if (m >= 1000) "%.2f km".format(java.util.Locale.US, m / 1000).replace(".", ",") else "%.0f m".format(java.util.Locale.US, m)
