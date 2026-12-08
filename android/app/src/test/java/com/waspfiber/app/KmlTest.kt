package com.waspfiber.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.ByteArrayOutputStream
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream

class KmlTest {
    private val kml = """<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2"><Document><name>Projeto</name>
<Style id="az"><LineStyle><color>ffff0000</color></LineStyle></Style>
<StyleMap id="m"><Pair><key>normal</key><styleUrl>#az</styleUrl></Pair></StyleMap>
<Folder><name>Caixas</name>
 <Placemark><name>CTO-101</name><description><![CDATA[Poste 33<br>Rua &amp; Praia]]></description>
  <Point><coordinates>-46.3301,-23.9601,0</coordinates></Point></Placemark>
 <Placemark><name>CEO 07 emenda</name><Point><coordinates>-46.3311,-23.9611</coordinates></Point></Placemark>
</Folder>
<Folder><name>Ocorrências</name>
 <Placemark><name>Rompimento Av. Ana Costa</name><Point><coordinates>-46.3331,-23.9631</coordinates></Point></Placemark>
</Folder>
<Placemark><name>Cabo 48FO</name><styleUrl>#m</styleUrl><MultiGeometry>
 <LineString><coordinates>-46.33,-23.96 -46.331,-23.961</coordinates></LineString>
 <LineString><coordinates>-46.34,-23.97 -46.341,-23.971</coordinates></LineString></MultiGeometry></Placemark>
<Placemark><name>Bairro</name><Polygon><outerBoundaryIs><LinearRing><coordinates>-46.3,-23.9 -46.31,-23.9 -46.3,-23.9</coordinates></LinearRing></outerBoundaryIs></Polygon></Placemark>
</Document></kml>"""

    private fun kmz(texto: String): ByteArray {
        val b = ByteArrayOutputStream()
        ZipOutputStream(b).use { z -> z.putNextEntry(ZipEntry("doc.kml")); z.write(texto.toByteArray()); z.closeEntry() }
        return b.toByteArray()
    }

    @Test fun leKmzComPastasLinhasEAreas() {
        val r = Kml.ler(kmz(kml))
        assertEquals(3, r.pontos.size)
        assertEquals(2, r.linhas.size)
        assertEquals(1, r.poligonos)
        assertEquals(listOf("CTO", "CEO", "FALHA"), r.pontos.map { it.tipo })
        assertEquals("Poste 33\nRua & Praia", r.pontos[0].desc)
        assertEquals("#0000ff", r.linhas[0].cor)
        assertEquals("Cabo 48FO (2)", r.linhas[1].nome)
        assertEquals(-23.9601, r.pontos[0].lat, 1e-9)
        assertEquals(listOf("Caixas", "Ocorrências"), Kml.grupos(r.pontos).map { it.pasta })
        assertTrue(Kml.grupos(r.pontos)[0].misturado)
    }

    @Test fun recusaEntidades() {
        var erro = false
        try { Kml.ler("<?xml version=\"1.0\"?><!DOCTYPE x [<!ENTITY a \"b\">]><kml>&a;</kml>".toByteArray()) }
        catch (e: Kml.ErroKml) { erro = true }
        assertTrue(erro)
    }

    @Test fun exportaELeDeVolta() {
        val itens = listOf(
            ItemDiagrama("r1", "Reserva 01", "RESERVA", "Rua A", -7.1, -35.9, 0, 0, "", 0.0, "", observacao = "40 m (cabo & caixa)"),
            ItemDiagrama("c1", "CTO 01", "CTO", "", -7.2, -35.8, 0, 0, "", 0.0, ""),
            ItemDiagrama("s1", "Sem lugar", "CTO", "", null, null, 0, 0, "", 0.0, ""))
        val tr = listOf(Tracado("t1", "Cabo A", "#00aa00", "aereo", "Rede", listOf(-7.1 to -35.9, -7.2 to -35.8)))
        val volta = Kml.ler(Kml.kmz(Kml.montarKml("Cidade", itens, tr)))
        assertEquals(mapOf("CTO 01" to "CTO", "Reserva 01" to "RESERVA"), volta.pontos.associate { it.nome to it.tipo })
        assertEquals("Rua A\n40 m (cabo & caixa)", volta.pontos.first { it.nome == "Reserva 01" }.desc)
        assertEquals("Rua A", volta.pontos.first { it.nome == "Reserva 01" }.endereco)
        assertEquals("#00aa00", volta.linhas.single().cor)
        assertEquals("Traçados / Rede", volta.linhas.single().pasta)
    }

    @Test fun adivinhaTipo() {
        assertEquals("POP", Kml.adivinharTipo("POP-CGE-ALU-01 (Campina Grande/PB)"))
        assertEquals("RESERVA", Kml.adivinharTipo("Reserva técnica 30m"))
        assertEquals("CTO", Kml.adivinharTipo("ponto 1", "CTOs"))
        assertEquals("", Kml.adivinharTipo("Poste 12"))
    }
}
