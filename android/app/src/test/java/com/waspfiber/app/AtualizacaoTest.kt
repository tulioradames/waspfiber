package com.waspfiber.app

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Test

class AtualizacaoTest {
    private val resposta = JSONObject("""
        {"desktop": {"versao": "B0.84", "url": "/baixar/WaspFiber-B0.84.exe", "sha256": "${"a".repeat(64)}"},
         "android": {"versao": "M0.34", "version_code": 34, "arquivo": "WaspFiber-M0.34.apk",
                     "url": "/baixar/WaspFiber-M0.34.apk", "tamanho": 12000000,
                     "sha256": "${"B".repeat(64)}", "notas": "Atualiza sozinho\n- Mapa novo\n\n"}}
    """.trimIndent())

    @Test fun versaoMaisNovaApareceComAsNotas() {
        val v = Atualizacao.interpretar(resposta, 33)
        assertNotNull(v)
        assertEquals("M0.34", v!!.versao)
        assertEquals(listOf("Atualiza sozinho", "Mapa novo"), v.notas)
        assertEquals("b".repeat(64), v.sha256)
    }

    @Test fun mesmaVersaoOuMaisNovaNaoAvisa() {
        assertNull(Atualizacao.interpretar(resposta, 34))
        assertNull(Atualizacao.interpretar(resposta, 40))
    }

    @Test fun semAndroidOuSemShaNaoAvisa() {
        assertNull(Atualizacao.interpretar(JSONObject("{}"), 1))
        val semSha = JSONObject(resposta.toString())
        semSha.getJSONObject("android").put("sha256", "")
        assertNull(Atualizacao.interpretar(semSha, 1))
    }

    @Test fun urlDoApkRelativaOuAbsoluta() {
        assertEquals("https://srv/baixar/a.apk", Atualizacao.urlDoApk("https://srv", "/baixar/a.apk"))
        assertEquals("https://srv/baixar/a.apk", Atualizacao.urlDoApk("https://srv/", "baixar/a.apk"))
        assertEquals("https://cdn.x/a.apk", Atualizacao.urlDoApk("https://srv", "https://cdn.x/a.apk"))
    }
}
