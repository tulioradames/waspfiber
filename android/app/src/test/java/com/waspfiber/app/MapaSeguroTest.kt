package com.waspfiber.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** Regras puras do download seguro do mapa (marca, ETag/If-Range, SHA-256). */
class MapaSeguroTest {
    @Test fun marcaNovaIdaEVolta() {
        val m = MarcaMapa("2026-12-09 10:00", "\"2026-12-09 10:00-1a2b3c-17f\"")
        assertEquals(m, lerMarcaMapa(textoMarcaMapa(m)))
        assertEquals(m, lerMarcaMapa(textoMarcaMapa(m).replace("\n", "\r\n")))
    }

    @Test fun marcaAntigaSoComVersaoNaoServe() {
        assertNull(lerMarcaMapa("2026-12-09 10:00"))
        assertFalse(podeContinuarMapa(lerMarcaMapa("2026-12-09 10:00"), "2026-12-09 10:00"))
    }

    @Test fun podeContinuarSoComMesmaVersaoEEtag() {
        assertTrue(podeContinuarMapa(MarcaMapa("v", "\"e\""), "v"))
        assertFalse(podeContinuarMapa(MarcaMapa("v", "\"e\""), "w"))
        assertFalse(podeContinuarMapa(MarcaMapa("v", ""), "v"))
        assertFalse(podeContinuarMapa(null, "v"))
    }

    @Test fun avaliaResposta() {
        val e = "\"a\""
        assertEquals(RespostaMapa.OK, avaliarRespostaMapa(206, true, e, e, 100, 100))
        assertEquals(RespostaMapa.MUDOU, avaliarRespostaMapa(206, true, e, "\"b\"", 100, 100))
        assertEquals(RespostaMapa.MUDOU, avaliarRespostaMapa(206, true, e, "", 100, 100))
        // If-Range nao bateu: o servidor mandou o arquivo todo
        assertEquals(RespostaMapa.MUDOU, avaliarRespostaMapa(200, true, e, e, 100, 100))
        // sem ETag guardada: 200 numa faixa = servidor antigo
        assertEquals(RespostaMapa.SEM_FAIXAS, avaliarRespostaMapa(200, true, "", "", 100, 100))
        // primeira resposta, sem ETag guardada: aceita (e passa a valer a dela)
        assertEquals(RespostaMapa.OK, avaliarRespostaMapa(206, true, "", e, 100, 100))
        assertEquals(RespostaMapa.OK, avaliarRespostaMapa(200, false, "", e, 100, 100))
        // tamanho diferente da lista: e outro arquivo
        assertEquals(RespostaMapa.MUDOU, avaliarRespostaMapa(206, true, "", e, 100, 120))
        assertEquals(RespostaMapa.OK, avaliarRespostaMapa(206, true, "", e, 100, -1))
    }

    @Test fun etagDefinidaPelaPrimeiraResposta() {
        val gravadas = ArrayList<String>()
        val et = Api.EtagMapa { gravadas.add(it) }
        assertEquals(RespostaMapa.OK, et.conferir(206, true, "\"a\"", 10, 10))
        assertEquals(RespostaMapa.MUDOU, et.conferir(206, true, "\"b\"", 10, 10))
        assertEquals("\"a\"", et.valor)
        assertEquals(listOf("\"a\""), gravadas)
    }

    @Test fun cabecalhos() {
        assertEquals(9000L, Api.totalDoContentRange("bytes 0-99/9000"))
        assertEquals(-1L, Api.totalDoContentRange("bytes 0-99/*"))
        assertEquals(-1L, Api.totalDoContentRange(null))
        assertEquals("\"x\"", Api.etagForte(" \"x\" "))
        assertEquals("", Api.etagForte("W/\"x\""))
        assertEquals("", Api.etagForte(null))
    }

    @Test fun sha256DaLista() {
        val h = "ab".repeat(32)
        assertEquals(h, normalizarSha256(h))
        assertEquals(h, normalizarSha256(" " + h.uppercase() + " "))
        assertEquals("", normalizarSha256(null))
        assertEquals("", normalizarSha256(""))
        assertEquals("", normalizarSha256("null"))
    }

    @Test fun sha256() {
        assertEquals("ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
            sha256Hex("abc".toByteArray().inputStream()))
        val grande = ByteArray(300_000) { it.toByte() }
        val esperado = java.security.MessageDigest.getInstance("SHA-256").digest(grande).joinToString("") { "%02x".format(it) }
        assertTrue(confereSha256(grande.inputStream(), esperado))
        assertTrue(confereSha256(grande.inputStream(), esperado.uppercase()))
        assertFalse(confereSha256(grande.inputStream(), "0".repeat(64)))
        assertTrue(confereSha256(grande.inputStream(), ""))      // servidor ainda calculando: nao confere
    }
}
