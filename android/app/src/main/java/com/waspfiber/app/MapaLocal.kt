package com.waspfiber.app

import android.content.Context
import android.graphics.drawable.BitmapDrawable
import androidx.lifecycle.Lifecycle
import org.osmdroid.events.MapEventsReceiver
import org.osmdroid.util.BoundingBox
import org.osmdroid.util.GeoPoint
import org.osmdroid.util.TileSystem
import org.osmdroid.views.CustomZoomButtonsController
import org.osmdroid.views.MapView
import org.osmdroid.views.overlay.MapEventsOverlay
import org.osmdroid.views.overlay.Marker
import org.osmdroid.views.overlay.Polyline
import kotlin.math.log2

/** O mapa do app: ruas OpenStreetMap / satélite Esri online, ou as ruas baixadas (Mapsforge). */
internal class MapaLocal(ctx: Context, fonte: String, toque: (GeoPoint) -> Unit) : BaseMapa {
    override val view = MapView(ctx).apply {
        setMultiTouchControls(true)
        zoomController.setVisibility(CustomZoomButtonsController.Visibility.NEVER)
        minZoomLevel = 3.0
        MapaOffline.aplicar(this, ctx, fonte)
        overlays.add(MapEventsOverlay(object : MapEventsReceiver {
            override fun singleTapConfirmedHelper(p: GeoPoint?): Boolean { p?.let(toque); return true }
            override fun longPressHelper(p: GeoPoint?) = false
        }))
    }
    private val linhas = mutableListOf<Polyline>()
    private val marcadores = linkedMapOf<String, Marker>()
    private var tecnico: Marker? = null
    // zoom equivalente a blocos de 256 dp (os pinos e o enquadramento ficam iguais em qualquer tela)
    private val ajuste = log2(256.0 * ctx.resources.displayMetrics.density / TileSystem.getTileSize())
    private var encerrado = false

    override fun ciclo(evento: Lifecycle.Event) {
        if (encerrado) return
        when (evento) {
            Lifecycle.Event.ON_RESUME -> view.onResume()
            Lifecycle.Event.ON_PAUSE -> view.onPause()
            Lifecycle.Event.ON_DESTROY -> { encerrado = true; view.onDetach() }
            else -> Unit
        }
    }

    override fun estilo(fonte: String, claro: Boolean) = MapaOffline.aplicar(view, view.context, fonte)
    override fun vista() = VistaMapa(GeoPoint(view.mapCenter), view.zoomLevelDouble - ajuste)
    override fun mover(vista: VistaMapa, animar: Boolean) {
        val z = (vista.zoom + ajuste).coerceIn(view.minZoomLevel, view.maxZoomLevel)
        if (animar) view.controller.animateTo(vista.centro, z, 600L)
        else { view.controller.setZoom(z); view.controller.setCenter(vista.centro) }
    }
    override fun enquadrar(pontos: List<GeoPoint>, margem: Float) {
        val borda = (minOf(view.width, view.height) * margem).toInt()
        view.zoomToBoundingBox(BoundingBox.fromGeoPoints(pontos), false, borda)
    }
    override fun projecao(): ProjecaoMapa {
        val proj = view.projection
        return { proj.toPixels(it, null) }
    }

    private fun montar() {
        view.overlays.removeAll { it is Marker || it is Polyline }
        tecnico?.let { view.overlays.add(it) }
        view.overlays.addAll(linhas)
        view.overlays.addAll(marcadores.values)
        view.invalidate()
    }

    override fun pinos(pinos: List<PinoMapa>) {
        val antigos = HashMap(marcadores)
        marcadores.clear()
        for (p in pinos.sortedBy { it.nivel }) {
            val m = antigos.remove(p.id) ?: Marker(view).apply {
                setAnchor(Marker.ANCHOR_CENTER, Marker.ANCHOR_CENTER)
            }
            if (m.position != p.ponto) m.position = p.ponto
            if ((m.icon as? BitmapDrawable)?.bitmap !== p.icone)
                m.icon = BitmapDrawable(view.resources, p.icone)
            m.title = p.titulo
            m.setOnMarkerClickListener { _, _ -> p.aoTocar(); true }
            m.isDraggable = p.aoArrastar != null
            p.aoArrastar?.let { arraste ->
                m.setOnMarkerDragListener(object : Marker.OnMarkerDragListener {
                    override fun onMarkerDragStart(m: Marker) = arraste.iniciar()
                    override fun onMarkerDrag(m: Marker) = arraste.mover(m.position)
                    override fun onMarkerDragEnd(m: Marker) = arraste.terminar(m.position)
                })
            }
            marcadores[p.id] = m
        }
        montar()
    }

    override fun posicao(pino: PinoMapa?) {
        if (pino == null) {
            if (tecnico != null) { tecnico = null; montar() }
            return
        }
        val m = tecnico ?: Marker(view).apply {
            setAnchor(Marker.ANCHOR_CENTER, Marker.ANCHOR_CENTER)
            setOnMarkerClickListener { _, _ -> false }
            tecnico = this
            montar()
        }
        if ((m.icon as? BitmapDrawable)?.bitmap !== pino.icone)
            m.icon = BitmapDrawable(view.resources, pino.icone)
        m.position = pino.ponto
        m.rotation = -pino.angulo
        view.invalidate()
    }

    override fun linhas(linhas: List<LinhaMapa>) {
        this.linhas.clear()
        for (l in linhas) this.linhas.add(Polyline(view).apply {
            setPoints(l.pontos)
            outlinePaint.color = l.cor
            outlinePaint.strokeWidth = l.largura
            setOnClickListener { _, _, _ -> l.aoTocar?.invoke(); l.aoTocar != null }
        })
        montar()
    }
    override fun moverLinha(pontos: List<GeoPoint>) {
        linhas.firstOrNull()?.setPoints(pontos)
        view.invalidate()
    }
}
