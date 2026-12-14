package com.waspfiber.app

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** M0.35: imagens nos equipamentos (o mesmo campo do PC B0.86) */
class ImagensTest {
    private val png = byteArrayOf(0x89.toByte(), 'P'.code.toByte(), 'N'.code.toByte(), 'G'.code.toByte(), 13, 10, 26, 10, 1, 2, 3)
    private val jpg = byteArrayOf(0xFF.toByte(), 0xD8.toByte(), 0xFF.toByte(), 0xE0.toByte(), 5, 6)

    @Test fun idEOsha256ComAExtensao() {
        val id = Imagens.idDe(png)!!
        assertTrue(id.endsWith(".png") && Imagens.idValido(id))
        assertTrue(Imagens.idDe(jpg)!!.endsWith(".jpg"))
        assertNull(Imagens.idDe("MZ exe".toByteArray()))
        assertEquals(64, id.substringBefore(".").length)
    }

    @Test fun fotosDoLocalVemNoResumo() {
        val a = InfoImagem("a".repeat(64) + ".jpg", "b".repeat(64) + ".png", "poste.jpg", "2026-12-07 10:00", "Ana")
        val resumo = JSONObject().put("id", "cto-1").put("titulo", "CTO 1").put("tipo", "CTO")
            .put("imagens", org.json.JSONArray().put(a.json()).put(JSONObject().put("id", "../x.jpg")))
        assertEquals(listOf(a), Api.itemDe(resumo).imagens)        // id invalido fica de fora
        assertEquals(emptyList<InfoImagem>(), Api.itemDe(JSONObject().put("id", "x")).imagens)
    }

    @Test fun observacaoEReservaFalha() {
        val r = Api.itemDe(JSONObject().put("id", "reserva-01").put("titulo", "Reserva 01").put("tipo", "RESERVA")
            .put("observacao", "40 m no poste").put("observacao_por", "Ana").put("observacao_em", "2026-12-07 10:00"))
        assertEquals("40 m no poste", r.observacao)
        assertEquals("Ana", r.observacaoPor)
        assertTrue(r.semDiagrama)
        assertTrue(!Api.itemDe(JSONObject().put("id", "c").put("tipo", "CTO")).semDiagrama)
        assertEquals("", Api.itemDe(JSONObject().put("id", "c")).observacao)
        assertEquals(listOf("POP", "CEO", "CTO", "RESERVA", "FALHA", "POSTE"), Tipos.todos)
        assertEquals("Reserva Técnica", Tipos.rotulo("RESERVA"))
        assertEquals("Reserva", Tipos.prefixoNome("RESERVA"))
        val local = Local.novoDiagrama("FALHA", "Falha 01", "Santos", "", null, null, "cabo rompido")
        assertEquals("cabo rompido", local.getJSONObject("local").getString("obs"))
    }

    @Test fun idNaoSaiDaPasta() {
        assertTrue(!Imagens.idValido("../../segredo.jpg"))
        assertTrue(!Imagens.idValido("abc.jpg"))
    }

    @Test fun anexarERemoverNoMesmoJsonDoPc() {
        val m = Modelo(JSONObject("""{"versao":"B0.86","equipamentos":[{"id":"EQ1","nome":"CTO","tipo":"ACOMODADOR","modulos":[]}],"fusoes":[]}"""))
        val a = InfoImagem("a".repeat(64) + ".jpg", "b".repeat(64) + ".png", "foto.jpg", "2026-12-04 10:00", "Ana")
        val b = InfoImagem("c".repeat(64) + ".jpg", "", "outra.jpg", "", "")
        m.anexarImagem("EQ1", a)
        m.anexarImagem("EQ1", b)
        m.anexarImagem("EQ1", a)                       // repetida nao entra de novo
        assertEquals(listOf(a, b), m.imagens("EQ1"))
        val json = m.json.getJSONArray("equipamentos").getJSONObject(0).getJSONArray("imagens").getJSONObject(0)
        assertEquals("foto.jpg", json.getString("nome"))
        assertEquals(a.mini, json.getString("mini"))
        val pos = m.removerImagem("EQ1", a.id)
        assertEquals(0, pos)
        assertEquals(listOf(b), m.imagens("EQ1"))
        m.anexarImagem("EQ1", a, pos)                  // desfazer volta pro mesmo lugar
        assertEquals(listOf(a, b), m.imagens("EQ1"))
        m.removerImagem("EQ1", a.id); m.removerImagem("EQ1", b.id)
        assertTrue(!m.json.getJSONArray("equipamentos").getJSONObject(0).has("imagens"))
    }
}
