package com.waspfiber.app

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

class ModeloTest {
    private fun novo() = Modelo(JSONObject().put("versao", "M0.2").put("equipamentos", org.json.JSONArray())
        .put("fusoes", org.json.JSONArray()).put("_contador", 0).put("_contador_fusao", 0).put("_contador_ordem", 0))

    @Test
    fun redeCompleta() {
        val m = novo()
        val cabo = m.adicionarEquipamento(Modelo.CABO, "Cabo 12FO", 12)
        val dio = m.adicionarEquipamento(Modelo.DIO, "DIO 01", 24)
        val cto = m.adicionarEquipamento(Modelo.ACOMODADOR, "CTO 03", 2)
        val olt = m.adicionarEquipamento("OLT", "OLT", 0)
        val placa = m.adicionarPlaca(olt.id, "GPON-16")
        val sw = m.adicionarEquipamento("SWITCH", "SW", 0)
        m.adicionarGrupamento(sw.id, "SFP", 4)
        assertEquals("CABO-001", cabo.id)
        assertEquals("ACOMODADOR-003", cto.id)
        val split = m.equipamento(cto.id)!!.modulos
        assertEquals(listOf("ACOMODADOR-003-SPLIT-01", "ACOMODADOR-003-SPLIT-02"), split.map { it.id })
        assertEquals("ENT", split[0].portas[0].rotulo)
        assertEquals("S8", split[0].portas[8].rotulo)

        // fibras 1..4 do cabo (ponta A) na traseira do DIO 1..4
        assertEquals(4, m.criarEmSequencia(Ponta(cabo.id, "A", 1), Ponta(dio.id, "T", 1), 4, "Cliente #"))
        assertEquals("Cliente 3", m.fusoes()[2].rotulo)
        m.criarFusao(Ponta(dio.id, "F", 1), Ponta(olt.id, placa.id, 1), "PON 0")
        m.criarFusao(Ponta(cabo.id, "B", 1), Ponta(cto.id, split[0].id, 1))
        assertEquals("FUS-0006", m.fusoes().last().id)

        // ocupada / ela mesma / fora do intervalo
        assertThrows(ErroModelo::class.java) { m.criarFusao(Ponta(cabo.id, "A", 1), Ponta(dio.id, "T", 9)) }
        assertThrows(ErroModelo::class.java) { m.criarFusao(Ponta(dio.id, "T", 9), Ponta(dio.id, "T", 9)) }
        assertThrows(ErroModelo::class.java) { m.criarFusao(Ponta(dio.id, "T", 25), Ponta(dio.id, "T", 9)) }
        // sequencia que bate numa ocupada nao cria nada
        val antes = m.fusoes().size
        assertThrows(ErroModelo::class.java) { m.criarEmSequencia(Ponta(cabo.id, "A", 3), Ponta(dio.id, "T", 10), 3) }
        assertEquals(antes, m.fusoes().size)

        assertEquals("Cabo 12FO fibra 4 (azul) ponta A", m.nomePonta(Ponta(cabo.id, "A", 4)))
        assertEquals("DIO 01 porta 1 (frente)", m.nomePonta(Ponta(dio.id, "F", 1)))
        assertEquals(4 to 12, m.ocupacao(m.equipamento(cabo.id)!!))

        // remove fusao e equipamento
        m.removerFusao("FUS-0002")
        assertEquals(5, m.fusoes().size)
        m.removerEquipamento(sw.id)
        assertEquals(4, m.equipamentos().size)

        // vai pro PC conferir (teste_modelo_android.py)
        File(System.getProperty("java.io.tmpdir"), "waspfiber_android_modelo.json").writeText(m.json.toString(1))
    }

    @Test
    fun caboEntreLocais() {
        val pop = novo()
        pop.json.put("local", JSONObject().put("tipo", "POP").put("nome", "POP Centro"))
        val olt = pop.adicionarEquipamento("OLT", "OLT", 0)
        val pl = pop.adicionarPlaca(olt.id, "GPON-16")
        val dio = pop.adicionarEquipamento(Modelo.DIO, "DIO", 12)
        val cPop = pop.adicionarEquipamento(Modelo.CABO, "Cabo Rua A", 12)
        pop.criarFusao(Ponta(olt.id, pl.id, 1), Ponta(dio.id, "F", 1))
        pop.criarFusao(Ponta(dio.id, "T", 1), Ponta(cPop.id, "A", 1))
        pop.definirPotencia(Ponta(olt.id, pl.id, 1), 5.0)
        val cto = novo()
        cto.json.put("local", JSONObject().put("tipo", "CTO").put("nome", "CTO Prata 01"))
        val cCto = cto.adicionarEquipamento(Modelo.CABO, "Cabo Rua A", 12)
        val aco = cto.adicionarEquipamento(Modelo.ACOMODADOR, "Acomodador", 0)
        val sp = cto.adicionarSplitter(aco.id, "1x8 - CTO")
        cto.criarFusao(Ponta(cCto.id, "B", 1), Ponta(aco.id, sp.id, 1))
        assertEquals("B", Enlaces.pontaDeSaida(pop, cPop.id, "B"))
        assertEquals("A", Enlaces.pontaDeSaida(cto, cCto.id, "B"))
        val rota = listOf(-7.2245 to -35.8790, -7.2210 to -35.8830, -7.2170 to -35.8905)
        val metros = Enlaces.distancia(rota)
        Enlaces.definir(pop.json, cPop.id, JSONObject().put("diagrama", "cto-prata-01").put("cabo", cCto.id)
            .put("titulo", "CTO Prata 01").put("saida", "B").put("saida_outro", "A")
            .put("rota", Enlaces.rotaJson(rota)).put("metros", metros))
        Enlaces.definir(cto.json, cCto.id, JSONObject().put("diagrama", "pop-centro").put("cabo", cPop.id)
            .put("titulo", "POP Centro").put("saida", "A").put("saida_outro", "B")
            .put("rota", Enlaces.rotaJson(rota.reversed())).put("metros", metros))
        assertEquals(listOf("pop-centro"), Enlaces.ligados(cto.json))
        val comp = Enlaces.composta(cto.json, "cto-prata-01", mapOf("pop-centro" to pop.json))
        val pot = comp.calcularPotencias()
        val esperado = 5.0 - 0.1 - 0.5 - 0.1 - Enlaces.perda(metros) - 0.1
        assertEquals(esperado, pot.portas[Ponta(aco.id, sp.id, 1)]!!, 1e-9)
        assertTrue(comp.equipamentos().any { it.nome.startsWith("POP Centro · ") })
        // sem o outro lado carregado: so o local, sem sinal
        assertTrue(Enlaces.composta(cto.json, "cto-prata-01", emptyMap()).calcularPotencias().fontes.isEmpty())
        val saida = JSONObject()
        for ((k, v) in pot.portas) saida.put("${k.eq}|${k.modulo}|${k.porta}", v)
        File(System.getProperty("java.io.tmpdir"), "waspfiber_android_enlace.json").writeText(
            JSONObject().put("pop", pop.json).put("cto", cto.json).put("portas", saida).put("metros", metros).toString(1))
    }

    @Test
    fun ceoECtoSoCaboEAcomodador() {
        for (local in listOf("CEO", "CTO")) {
            val m = novo()
            m.json.put("local", JSONObject().put("tipo", local).put("nome", "X"))
            assertEquals(listOf(Modelo.CABO, Modelo.ACOMODADOR), m.tiposPermitidos())
            m.adicionarEquipamento(Modelo.CABO, "C", 12)
            m.adicionarEquipamento(Modelo.ACOMODADOR, "A", 1, tipoSplitter = "1x8 - CTO")
            for (t in listOf(Modelo.DIO, "OLT", "SWITCH", "RB"))
                assertThrows(ErroModelo::class.java) { m.adicionarEquipamento(t, "x", 12) }
        }
        val pop = novo()
        pop.json.put("local", JSONObject().put("tipo", "POP"))
        assertEquals(Modelo.TODOS, pop.tiposPermitidos())
        assertEquals(Modelo.TODOS, novo().tiposPermitidos())
    }

    @Test
    fun sinalDaOltAteACto() {
        val m = novo()
        val olt = m.adicionarEquipamento("OLT", "OLT", 0)
        val placa = m.adicionarPlaca(olt.id, "GPON-16")
        val dio = m.adicionarEquipamento(Modelo.DIO, "DIO", 12)
        val cabo = m.adicionarEquipamento(Modelo.CABO, "Cabo", 12)
        val cto = m.adicionarEquipamento(Modelo.ACOMODADOR, "CTO", 0)
        val sp1 = m.adicionarSplitter(cto.id, "1x8")
        val sp2 = m.adicionarSplitter(cto.id, "1x8")
        // PON 0 -> frente DIO 1 -> traseira DIO 1 -> cabo f1 A..B -> splitter1 ENT -> S1 -> splitter2 ENT
        m.criarFusao(Ponta(olt.id, placa.id, 1), Ponta(dio.id, "F", 1))
        m.criarFusao(Ponta(dio.id, "T", 1), Ponta(cabo.id, "A", 1))
        m.criarFusao(Ponta(cabo.id, "B", 1), Ponta(cto.id, sp1.id, 1))
        m.criarFusao(Ponta(cto.id, sp1.id, 2), Ponta(cto.id, sp2.id, 1))
        val sp3 = m.adicionarSplitter(cto.id, "1x16 - CTO")
        assertEquals(17, sp3.portas.size)
        assertEquals("S16", sp3.portas.last().rotulo)
        m.criarFusao(Ponta(cto.id, sp2.id, 3), Ponta(cto.id, sp3.id, 1))
        m.definirPotencia(Ponta(olt.id, placa.id, 1), 5.0)
        m.definirPotencia(Ponta(olt.id, placa.id, 2), 3.0)
        assertThrows(ErroModelo::class.java) { m.definirPotencia(Ponta(dio.id, "F", 1), 5.0) }
        val pot = m.calcularPotencias()
        // 5 - 0,1 (fusao) - 0,5 (conector) - 0,1 - 0,1 - 10,5 - 0,1 - 10,5 = -16,9
        assertEquals(-16.9, pot.portas[Ponta(cto.id, sp2.id, 5)]!!, 1e-9)
        // ... -10,5 (S2 do splitter 2) -0,1 (fusao) -13,7 (1x16 - CTO) = -30,7
        assertEquals(-30.7, pot.portas[Ponta(cto.id, sp3.id, 9)]!!, 1e-9)
        assertEquals("alerta", classificarPotencia(-26.0))
        assertEquals("-16,8 dBm", formatarDbm(-16.8))
        val saida = org.json.JSONObject()
        for ((k, v) in pot.portas) saida.put("${k.eq}|${k.modulo}|${k.porta}", v)
        File(System.getProperty("java.io.tmpdir"), "waspfiber_android_sinal.json")
            .writeText(org.json.JSONObject().put("rede", m.json).put("portas", saida).toString(1))
    }

    @Test
    fun splitterDesbalanceado() {
        // balanceados primeiro, depois os 10 desbalanceados 1x2
        val tipos = Modelo.SPLITTERS.keys.toList()
        assertEquals(listOf("1x2", "1x4", "1x8", "1x16", "1x32", "1x64", "1x8 - CTO", "1x16 - CTO"), tipos.take(8))
        assertEquals(listOf("1x2 1/99", "1x2 5/95", "1x2 10/90", "1x2 15/85", "1x2 20/80", "1x2 25/75",
                            "1x2 30/70", "1x2 35/65", "1x2 40/60", "1x2 45/55"), tipos.drop(8))
        assertTrue(tipos.drop(8).all { Modelo.SPLITTERS[it] == 2 && it in PERDA_SPLITTER_DESBAL_DB })
        // rotulos: S1 = derivacao (menor %), S2 = passagem; balanceado continua ENT/Sx
        assertEquals("ENT", novo().rotuloPorta(Modelo.ACOMODADOR, "1x2 10/90", 1))
        assertEquals("S1 10%", novo().rotuloPorta(Modelo.ACOMODADOR, "1x2 10/90", 2))
        assertEquals("S2 90%", novo().rotuloPorta(Modelo.ACOMODADOR, "1x2 10/90", 3))
        assertEquals("S1 1%", novo().rotuloPorta(Modelo.ACOMODADOR, "1x2 1/99", 2))
        assertEquals("S2", novo().rotuloPorta(Modelo.ACOMODADOR, "1x2", 3))
        assertEquals("Porta 2", novo().rotuloPorta(Modelo.ACOMODADOR, "1x2 tipo-novo", 2))
        // perda por saida
        assertEquals(20.0, perdaSplitter("1x2 1/99", 2), 1e-9)
        assertEquals(0.3, perdaSplitter("1x2 1/99", 3), 1e-9)
        assertEquals(3.8, perdaSplitter("1x2 45/55", 2), 1e-9)
        assertEquals(2.9, perdaSplitter("1x2 45/55", 3), 1e-9)
        assertEquals(10.5, perdaSplitter("1x8", 7), 1e-9)
        assertEquals(0.0, perdaSplitter("tipo-novo", 2), 1e-9)
        assertEquals(3.7, PERDA_SPLITTER_DB["1x2"]!!, 1e-9)

        // rastreio: OLT 5 dBm -> cabo -> 1x2 10/90; a S2 (passagem) alimenta um 1x8
        val m = novo()
        val olt = m.adicionarEquipamento("OLT", "OLT", 0)
        val placa = m.adicionarPlaca(olt.id, "GPON-16")
        val cabo = m.adicionarEquipamento(Modelo.CABO, "Cabo", 12)
        val aco = m.adicionarEquipamento(Modelo.ACOMODADOR, "CTO", 0)
        val sd = m.adicionarSplitter(aco.id, "1x2 10/90")
        val s8 = m.adicionarSplitter(aco.id, "1x8")
        assertEquals(listOf("ENT", "S1 10%", "S2 90%"), sd.portas.map { it.rotulo })
        m.criarFusao(Ponta(olt.id, placa.id, 1), Ponta(cabo.id, "A", 1))
        m.criarFusao(Ponta(cabo.id, "B", 1), Ponta(aco.id, sd.id, 1))
        m.criarFusao(Ponta(aco.id, sd.id, 3), Ponta(aco.id, s8.id, 1))
        m.definirPotencia(Ponta(olt.id, placa.id, 1), 5.0)
        val pot = m.calcularPotencias()
        assertEquals(5.0 - 0.2 - 10.5, pot.portas[Ponta(aco.id, sd.id, 2)]!!, 1e-9)    // S1 10%
        assertEquals(5.0 - 0.2 - 0.6, pot.portas[Ponta(aco.id, sd.id, 3)]!!, 1e-9)     // S2 90%
        assertEquals(5.0 - 0.3 - 0.6 - 10.5, pot.portas[Ponta(aco.id, s8.id, 9)]!!, 1e-9)
        // subindo da S1 ate a ENT tambem vale a perda da S1
        val sobe = m.rastrear(Ponta(aco.id, sd.id, 2), null)
        assertEquals(10.5, sobe.filhos.first { it.ponta == Ponta(aco.id, sd.id, 1) }.perda, 1e-9)
        assertTrue(m.nomePonta(Ponta(aco.id, sd.id, 2)).endsWith("S1 10%"))
        // salvar/abrir (o json) guarda o tipo
        val volta = Modelo(JSONObject(m.json.toString()))
        assertEquals("S2 90%", volta.equipamento(aco.id)!!.modulos.first { it.id == sd.id }.portas[2].rotulo)
    }
}
