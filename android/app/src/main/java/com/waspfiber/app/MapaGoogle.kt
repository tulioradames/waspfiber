package com.waspfiber.app

import android.content.Context
import android.graphics.Bitmap
import android.util.LruCache
import androidx.lifecycle.Lifecycle
import com.google.android.gms.maps.CameraUpdateFactory
import com.google.android.gms.maps.GoogleMap
import com.google.android.gms.maps.GoogleMapOptions
import com.google.android.gms.maps.MapView
import com.google.android.gms.maps.model.*
import org.osmdroid.util.GeoPoint

private fun GeoPoint.google() = LatLng(latitude, longitude)
private fun LatLng.local() = GeoPoint(latitude, longitude)
private fun tipo(fonte: String) = if (fonte == "satelite") GoogleMap.MAP_TYPE_HYBRID else GoogleMap.MAP_TYPE_NORMAL
private fun esquema(claro: Boolean) = if (claro) MapColorScheme.LIGHT else MapColorScheme.DARK

/** SDK nativo padrão. Sem Map ID, marcadores avançados, Street View ou API de rotas. */
internal class MapaGoogle(
    ctx: Context, private var fonte: String, private var claro: Boolean,
    private val toque: (GeoPoint) -> Unit, private val carregou: () -> Unit
) : BaseMapa {
    override val view = MapView(ctx, GoogleMapOptions()
        .mapType(tipo(fonte)).mapColorScheme(esquema(claro))
        .camera(CameraPosition.fromLatLngZoom(LatLng(-7.2, -36.5), 5f))
        .mapToolbarEnabled(false).zoomControlsEnabled(false)
        .tiltGesturesEnabled(false).rotateGesturesEnabled(false))
    private lateinit var mapa: GoogleMap
    private val icones = LruCache<Bitmap, BitmapDescriptor>(128)
    private val marcadores = mutableMapOf<String, Marker>()
    private val linhas = mutableListOf<Polyline>()
    private var tecnico: Marker? = null
    private var iniciado = false
    private var visivel = false
    private var encerrado = false
    private var esquemaAplicado = claro

    fun iniciar(pronto: () -> Unit) {
        view.getMapAsync { g ->
            if (encerrado) return@getMapAsync
            mapa = g
            g.setMinZoomPreference(3f)
            g.setMaxZoomPreference(21f)
            g.isIndoorEnabled = false
            estilo(fonte, claro)
            g.setOnMapClickListener { toque(it.local()) }
            g.setOnPoiClickListener { toque(it.latLng.local()) }
            g.setOnPolylineClickListener { (it.tag as? LinhaMapa)?.aoTocar?.invoke() }
            g.setOnMarkerClickListener { m ->
                if (m == tecnico) toque(m.position.local()) else (m.tag as? PinoMapa)?.aoTocar?.invoke()
                true
            }
            g.setOnMarkerDragListener(object : GoogleMap.OnMarkerDragListener {
                private fun arraste(m: Marker) = (m.tag as? PinoMapa)?.aoArrastar
                override fun onMarkerDragStart(m: Marker) { arraste(m)?.iniciar?.invoke() }
                override fun onMarkerDrag(m: Marker) { arraste(m)?.mover?.invoke(m.position.local()) }
                override fun onMarkerDragEnd(m: Marker) { arraste(m)?.terminar?.invoke(m.position.local()) }
            })
            pronto()
            g.setOnMapLoadedCallback { if (!encerrado) carregou() }
        }
    }

    override fun ciclo(evento: Lifecycle.Event) {
        if (encerrado) return
        when (evento) {
            Lifecycle.Event.ON_CREATE -> view.onCreate(null)
            Lifecycle.Event.ON_START -> { view.onStart(); iniciado = true }
            Lifecycle.Event.ON_RESUME -> { view.onResume(); visivel = true }
            Lifecycle.Event.ON_PAUSE -> { view.onPause(); visivel = false }
            Lifecycle.Event.ON_STOP -> { view.onStop(); iniciado = false }
            Lifecycle.Event.ON_DESTROY -> {
                encerrado = true
                if (visivel) view.onPause()
                if (iniciado) view.onStop()
                view.onDestroy()
            }
            else -> Unit
        }
    }

    override fun estilo(fonte: String, claro: Boolean) {
        this.fonte = fonte
        this.claro = claro
        if (!::mapa.isInitialized) return
        if (mapa.mapType != tipo(fonte)) mapa.mapType = tipo(fonte)
        if (claro != esquemaAplicado) {
            mapa.mapColorScheme = esquema(claro)
            esquemaAplicado = claro
        }
    }

    override fun vista() = mapa.cameraPosition.let { VistaMapa(it.target.local(), it.zoom.toDouble()) }
    override fun mover(vista: VistaMapa, animar: Boolean) {
        val camera = CameraUpdateFactory.newLatLngZoom(vista.centro.google(), vista.zoom.toFloat())
        if (animar) mapa.animateCamera(camera, 600, null) else mapa.moveCamera(camera)
    }
    override fun enquadrar(pontos: List<GeoPoint>, margem: Float) {
        val caixa = LatLngBounds.builder()
        pontos.forEach { caixa.include(it.google()) }
        val borda = (minOf(view.width, view.height) * margem).toInt()
        mapa.moveCamera(CameraUpdateFactory.newLatLngBounds(caixa.build(), view.width, view.height, borda))
    }
    override fun projecao(): ProjecaoMapa {
        val proj = mapa.projection
        return { proj.toScreenLocation(it.google()) }
    }

    private fun atualizar(m: Marker?, p: PinoMapa): Marker? {
        val antes = m?.tag as? PinoMapa
        fun icone() = icones.get(p.icone) ?: BitmapDescriptorFactory.fromBitmap(p.icone).also {
            icones.put(p.icone, it)
        }
        val novo = if (m == null) {
            mapa.addMarker(MarkerOptions().position(p.ponto.google()).anchor(0.5f, 0.5f).icon(icone())
                .title(p.titulo).rotation(p.angulo).zIndex(p.nivel.toFloat()).draggable(p.aoArrastar != null))
        } else {
            if (antes?.ponto != p.ponto) m.position = p.ponto.google()
            if (antes?.icone !== p.icone) m.setIcon(icone())
            if (antes?.nivel != p.nivel) m.zIndex = p.nivel.toFloat()
            if (antes?.titulo != p.titulo) m.title = p.titulo
            if (antes?.angulo != p.angulo) m.rotation = p.angulo
            m
        }
        novo?.tag = p
        return novo
    }

    override fun pinos(pinos: List<PinoMapa>) {
        val manter = HashSet<String>()
        for (p in pinos) {
            manter.add(p.id)
            atualizar(marcadores[p.id], p)?.let { marcadores[p.id] = it }
        }
        marcadores.keys.filterNot { it in manter }.forEach { marcadores.remove(it)?.remove() }
    }

    override fun posicao(pino: PinoMapa?) {
        if (pino == null) { tecnico?.remove(); tecnico = null }
        else tecnico = atualizar(tecnico, pino)
    }

    override fun linhas(linhas: List<LinhaMapa>) {
        while (this.linhas.size > linhas.size) this.linhas.removeAt(this.linhas.lastIndex).remove()
        linhas.forEachIndexed { i, l ->
            val linha = this.linhas.getOrNull(i) ?: mapa.addPolyline(PolylineOptions().zIndex(i.toFloat()))
                .also { this.linhas.add(it) }
            val antes = linha.tag as? LinhaMapa
            if (antes?.pontos != l.pontos) linha.points = l.pontos.map { it.google() }
            if (antes?.largura != l.largura) linha.width = l.largura
            if (antes?.cor != l.cor) linha.color = l.cor
            linha.isClickable = l.aoTocar != null
            linha.tag = l
        }
    }

    override fun moverLinha(pontos: List<GeoPoint>) {
        linhas.firstOrNull()?.points = pontos.map { it.google() }
    }
}
