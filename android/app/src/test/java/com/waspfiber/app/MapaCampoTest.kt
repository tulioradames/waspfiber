package com.waspfiber.app

import android.view.View
import androidx.lifecycle.Lifecycle
import org.junit.Assert.*
import org.junit.Test
import org.osmdroid.util.GeoPoint

class MapaCampoTest {
    @Test fun googleSomenteComInternetChaveEServicos() {
        assertTrue(usarGoogle(true, true, true, false))
        assertFalse(usarGoogle(false, true, true, false))
        assertFalse(usarGoogle(true, false, true, false))
        assertFalse(usarGoogle(true, true, false, false))
        assertFalse(usarGoogle(true, true, true, true))
    }

    private class BaseTeste : BaseMapa {
        override val view: View get() = error("Teste sem tela")
        var atual = VistaMapa(GeoPoint(0.0, 0.0), 4.0)
        var enquadrados = emptyList<GeoPoint>()
        var tracados = emptyList<LinhaMapa>()
        override fun vista() = atual
        override fun mover(vista: VistaMapa, animar: Boolean) { atual = vista }
        override fun enquadrar(pontos: List<GeoPoint>, margem: Float) { enquadrados = pontos }
        override fun projecao(): ProjecaoMapa = error("Teste sem tela")
        override fun pinos(pinos: List<PinoMapa>) {}
        override fun linhas(linhas: List<LinhaMapa>) { tracados = linhas }
        override fun posicao(pino: PinoMapa?) {}
        override fun moverLinha(pontos: List<GeoPoint>) {}
        override fun estilo(fonte: String, claro: Boolean) {}
        override fun ciclo(evento: Lifecycle.Event) {}
    }

    private val a = GeoPoint(-7.2, -35.9)
    private val b = GeoPoint(-7.21, -35.88)

    @Test fun chegadaAssincronaMantemUltimoPedido() {
        val mapa = MapaCampo()
        mapa.enquadrar(listOf(a, b))
        mapa.localizar(b)
        val base = BaseTeste()
        mapa.conectar(base)
        assertEquals(b, base.vista().centro)
        assertTrue(base.enquadrados.isEmpty())
    }

    @Test fun trocaDeBasePreservaPosicaoZoomELinhas() {
        val mapa = MapaCampo()
        val online = BaseTeste()
        val local = BaseTeste()
        val pontos = listOf(a, b)
        mapa.linhas = listOf(LinhaMapa(pontos, 42, 6f))
        mapa.enquadrar(pontos)
        mapa.conectar(online)
        assertEquals(pontos, online.enquadrados)
        online.atual = VistaMapa(b, 18.6)
        mapa.desconectar()
        mapa.conectar(local)
        assertEquals(online.atual, local.atual)
        assertEquals(pontos, local.tracados.single().pontos)
        assertTrue(local.enquadrados.isEmpty())
    }

    @Test fun pontosSobrepostosNaoGeramLimitesVazios() {
        val mapa = MapaCampo()
        val base = BaseTeste()
        mapa.conectar(base)
        mapa.enquadrar(listOf(a, a))
        assertEquals(a, base.atual.centro)
        assertEquals(17.0, base.atual.zoom, 0.01)
        assertTrue(base.enquadrados.isEmpty())
    }
}
