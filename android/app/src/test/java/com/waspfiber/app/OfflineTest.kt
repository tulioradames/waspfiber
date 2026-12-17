package com.waspfiber.app

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** M1.6: troca de ids ao sincronizar, ordem da fila e o contrato novo do servidor (B1.9) */
class OfflineTest {
    private fun diagrama(tipo: String, poste: String = "", cabos: List<String> = emptyList()): JSONObject {
        val eqs = JSONArray()
        cabos.forEachIndexed { i, d ->
            eqs.put(JSONObject().put("id", "c$i").put("tipo", "CABO").put("enlace", JSONObject().put("diagrama", d)))
        }
        return JSONObject().put("local", JSONObject().put("tipo", tipo).put("nome", tipo).put("poste", poste))
            .put("equipamentos", eqs)
    }

    @Test fun posteCriadoSemInternetTrocaNoQueEstaPresoNele() {
        val cto = diagrama("CTO", poste = "local-1", cabos = listOf("local-1", "d9"))
        assertTrue(Referencias.trocar(cto, mapOf("local-1" to "d42")))
        assertEquals("d42", cto.getJSONObject("local").getString("poste"))
        val eqs = cto.getJSONArray("equipamentos")
        assertEquals("d42", eqs.getJSONObject(0).getJSONObject("enlace").getString("diagrama"))
        assertEquals("d9", eqs.getJSONObject(1).getJSONObject("enlace").getString("diagrama"))
        // nada pra trocar
        assertFalse(Referencias.trocar(diagrama("CEO", poste = "d1"), mapOf("local-1" to "d42")))
        assertFalse(Referencias.trocar(diagrama("CEO"), mapOf("" to "x")))
    }

    @Test fun listaGuardadaTambemTrocaOPoste() {
        val item = JSONObject().put("id", "x").put("poste", "local-1")
            .put("cabos", JSONArray().put(JSONObject().put("enlace", JSONObject().put("diagrama", "local-1"))))
        assertTrue(Referencias.trocarNoResumo(item, mapOf("local-1" to "d42")))
        assertEquals("d42", item.getString("poste"))
        assertEquals("d42", item.getJSONArray("cabos").getJSONObject(0).getJSONObject("enlace").getString("diagrama"))
    }

    @Test fun postesSobemAntesDoQueFicaPresoNeles() {
        fun fila(did: String, tipo: String, criar: Boolean, quando: Long) = JSONObject().put("diagrama", did)
            .put("criar", criar).put("quando", quando).put("conteudo", diagrama(tipo))
        val ordem = listOf(fila("a", "CTO", false, 1), fila("b", "CTO", true, 2), fila("c", "POSTE", true, 3),
                           fila("d", "CEO", true, 4), fila("e", "POSTE", false, 0))
            .sortedWith(Referencias.ordemEnvio).map { it.getString("diagrama") }
        assertEquals(listOf("c", "b", "d", "e", "a"), ordem)
    }

    @Test fun posteLocalSoQuandoAindaNaoSubiu() {
        assertEquals("local-1", Referencias.posteLocal(diagrama("CTO", poste = "local-1"), "local-"))
        assertEquals("", Referencias.posteLocal(diagrama("CTO", poste = "d1"), "local-"))
        assertEquals("", Referencias.posteLocal(JSONObject(), "local-"))
    }

    @Test fun idClienteSoComCaracteresAceitos() {
        assertTrue(Api.idClienteValido("local-1734400000000"))
        assertTrue(Api.idClienteValido("local-recriar-1.2_3"))
        assertFalse(Api.idClienteValido(""))
        assertFalse(Api.idClienteValido("local 1"))
        assertFalse(Api.idClienteValido("x".repeat(101)))
    }

    @Test fun mensagemDoServidorAparece() {
        assertEquals("Confirme o e-mail", Api.mensagemDeErro(JSONObject().put("erro", "Confirme o e-mail"), 403))
        assertEquals("Espere 1 minuto", Api.mensagemDeErro(JSONObject().put("mensagem", "Espere 1 minuto"), 429))
        assertTrue(Api.mensagemDeErro(JSONObject(), 429).contains("minuto"))
        assertEquals("O servidor respondeu 500.", Api.mensagemDeErro(JSONObject(), 500))
    }

    @Test fun respostaSemCampoViraErroServidor() {
        val e = try { Api.lerResposta { JSONObject().getString("token") }; null } catch (e: ErroServidor) { e }
        assertTrue(e != null && !e.semConexao)
    }

    @Test fun contaCriadaMostraAMensagemDoServidor() {
        assertEquals("Abra o link no seu e-mail.", textoContaCriada(JSONObject().put("mensagem", "Abra o link no seu e-mail.")))
        assertTrue(textoContaCriada(JSONObject().put("status", "confirmar")).contains("link"))
        assertTrue(textoContaCriada(JSONObject().put("status", "ativo")).contains("Já pode entrar"))
    }

    @Test fun pilhaDeTelasVoltaDepoisDaMorteDoProcesso() {
        val cid = Cidade("c1", "Campina", "PB", "Campina - PB", 3)
        val item = Api.itemDe(JSONObject().put("id", "d1").put("titulo", "CTO 1").put("tipo", "CTO")
            .put("lat", -7.2).put("lon", -35.9).put("versao", "v3").put("poste", "p1"))
            .copy(noPoste = listOf("x"), juntoDe = "")
        val pilha = listOf(Tela.Cidades, Tela.Mapa(cid), Tela.Fusoes(cid, item))
        val volta = PilhaSalva.restaurar(PilhaSalva.salvar(pilha))!!
        assertEquals(3, volta.size)
        assertEquals(Tela.Mapa(cid), volta[1])
        val f = volta[2] as Tela.Fusoes
        assertEquals("d1", f.item.id); assertEquals("v3", f.item.versao); assertEquals(-7.2, f.item.lat!!, 1e-9)
        assertEquals(listOf("x"), f.item.noPoste); assertEquals("p1", f.item.poste)
        assertNull(PilhaSalva.restaurar("isto nao e json"))
    }

    @Test fun chaveDoPinoMudaSoComOQueAparece() {
        assertEquals(Tipos.chavePino("CTO", false, 0, true, 2f), Tipos.chavePino("CTO", false, 0, true, 2f))
        assertFalse(Tipos.chavePino("CTO", true, 0, true, 2f) == Tipos.chavePino("CTO", false, 0, true, 2f))
    }
}
