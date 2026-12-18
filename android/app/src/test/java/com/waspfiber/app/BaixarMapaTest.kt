package com.waspfiber.app

import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.fail
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.io.File
import java.net.InetAddress
import java.net.ServerSocket
import java.net.Socket
import java.nio.file.Files

/** M0.41: download do mapa em faixas (4 conexoes), retomando de onde parou.
 *  Download seguro: If-Range/ETag (arquivo trocado no servidor no meio) e SHA-256 no fim. */
class BaixarMapaTest {
    private lateinit var srv: ServerSocket
    @Volatile private var dados = ByteArray(9_000_000) { i -> ((i * 31) xor (i shr 7)).toByte() }
    /** ETag do arquivo no servidor (null = servidor antigo, sem ETag) */
    @Volatile private var etag: String? = null
    /** chamado a cada pedido (numero do pedido, a partir de 1), antes de responder: pra trocar o arquivo */
    @Volatile private var antesDeResponder: (Int) -> Unit = {}
    private val pedidos = java.util.concurrent.atomic.AtomicInteger()
    private val faixasPedidas = java.util.Collections.synchronizedList(ArrayList<String>())
    /** If-Range de cada pedido ("" se nao veio) */
    private val ifRanges = java.util.Collections.synchronizedList(ArrayList<String>())
    @Volatile private var cortarDepois = Long.MAX_VALUE     // simula a conexao caindo
    @Volatile private var soAberta = false                   // simula o servidor antigo (so "bytes=N-")
    private lateinit var pasta: File

    private fun atender(s: Socket) {
        s.use {
            val ent = s.getInputStream().bufferedReader(Charsets.ISO_8859_1)
            var faixa = ""
            var ifRange = ""
            while (true) {
                val l: String = ent.readLine() ?: return
                if (l.isEmpty()) break
                if (l.startsWith("Range:", ignoreCase = true)) faixa = l.substringAfter(":").trim()
                if (l.startsWith("If-Range:", ignoreCase = true)) ifRange = l.substringAfter(":").trim()
            }
            faixasPedidas.add(faixa)
            ifRanges.add(ifRange)
            antesDeResponder(pedidos.incrementAndGet())
            val dados = this.dados
            val etag = this.etag
            val m = Regex("bytes=(\\d+)-(\\d*)").matchEntire(faixa)
            var ini = 0; var fim = dados.size - 1; var parcial = false
            // If-Range de outro arquivo: ignora o Range e manda o arquivo todo (200)
            val mesmoArquivo = ifRange.isEmpty() || ifRange == etag
            if (m != null && mesmoArquivo && !(soAberta && m.groupValues[2].isNotEmpty())) {
                ini = m.groupValues[1].toInt()
                if (m.groupValues[2].isNotEmpty()) fim = minOf(m.groupValues[2].toInt(), dados.size - 1)
                parcial = ini > 0 || fim < dados.size - 1
            }
            val n = fim - ini + 1
            val o = s.getOutputStream()
            val cab = (if (parcial) "HTTP/1.1 206 Partial Content\r\n" else "HTTP/1.1 200 OK\r\n") +
                "Content-Length: $n\r\nContent-Range: bytes $ini-$fim/${dados.size}\r\n" +
                (if (etag != null) "ETag: $etag\r\n" else "") + "Connection: close\r\n\r\n"
            o.write(cab.toByteArray(Charsets.ISO_8859_1))
            var enviado = 0L
            var p = ini
            while (p <= fim) {
                val q = minOf(p + 65536, fim + 1)
                if (enviado + (q - p) > cortarDepois) { o.write(dados, p, (cortarDepois - enviado).toInt()); o.flush(); return }
                o.write(dados, p, q - p); enviado += q - p; p = q
            }
            o.flush()
        }
    }

    @Before fun subir() {
        pasta = Files.createTempDirectory("wf_mapa").toFile()
        srv = ServerSocket(0, 50, InetAddress.getByName("127.0.0.1"))
        Thread {
            while (!srv.isClosed) {
                val s: Socket = try { srv.accept() } catch (e: Exception) { break }
                Thread { try { atender(s) } catch (e: Exception) { } }.start()
            }
        }.apply { isDaemon = true }.start()
        Api.servidor = "http://127.0.0.1:${srv.localPort}"
        Api.token = "x"
    }

    @After fun descer() { srv.close(); pasta.deleteRecursively() }

    @Test fun baixaEmQuatroFaixas() = runBlocking {
        val parte = File(pasta, "ne.map.parte")
        var ultimo = 0L
        Api.baixarMapa("ne", parte, dados.size.toLong()) { feito, _ -> ultimo = feito }
        assertArrayEquals(dados, parte.readBytes())
        assertEquals(4, faixasPedidas.count { it.matches(Regex("bytes=\\d+-\\d+")) })
        assertEquals(dados.size.toLong(), ultimo)
        assertTrue(!File(parte.path + ".faixas").exists())
    }

    /** M1.10: os Range que a retomada tem que pedir: de onde cada faixa parou ate o fim dela.
     *  E nenhuma faixa com progresso gravado volta pro proprio comeco. */
    private fun pedidosDaRetomada(marcas: File): Set<String> {
        val fs = Api.lerFaixas(marcas, dados.size.toLong())!!
        assertTrue("alguma faixa andou: ${fs.map { it.toList() }}", fs.any { it[2] > it[0] })
        return fs.filter { it[2] < it[1] }.map { "bytes=${it[2]}-${it[1] - 1}" }.toSet()
    }

    @Test fun retomaDeOndeParou() = runBlocking {
        val parte = File(pasta, "ne.map.parte")
        cortarDepois = 700_000
        var caiu = false
        try { Api.baixarMapa("ne", parte, dados.size.toLong()) { _, _ -> } } catch (e: ErroServidor) { caiu = e.semConexao }
        assertTrue(caiu)
        val marcas = File(parte.path + ".faixas")
        val feito = Api.feitoDasFaixas(marcas, dados.size.toLong())!!
        assertTrue("feito=$feito", feito in 1L until dados.size.toLong())
        val esperadas = pedidosDaRetomada(marcas)
        cortarDepois = Long.MAX_VALUE
        faixasPedidas.clear()
        Api.baixarMapa("ne", parte, dados.size.toLong()) { _, _ -> }
        assertArrayEquals(dados, parte.readBytes())
        // M1.10: cada faixa continua exatamente de onde parou (nada baixado de novo)
        assertEquals(esperadas, faixasPedidas.toSet())
    }

    @Test fun continuaDownloadAntigoDeUmaConexao() = runBlocking {
        val parte = File(pasta, "ne.map.parte")
        parte.writeBytes(dados.copyOfRange(0, 5_000_000))   // M0.40 tinha baixado metade
        Api.baixarMapa("ne", parte, dados.size.toLong()) { _, _ -> }
        assertArrayEquals(dados, parte.readBytes())
        assertTrue(faixasPedidas.toString(), faixasPedidas.all { it.substringAfter("=").substringBefore("-").toLong() >= 5_000_000 })
    }

    @Test fun servidorAntigoVoltaPraUmaConexao() = runBlocking {
        soAberta = true
        val parte = File(pasta, "ne.map.parte")
        Api.baixarMapa("ne", parte, dados.size.toLong()) { _, _ -> }
        assertArrayEquals(dados, parte.readBytes())
    }

    // ---------------- download seguro (ETag / If-Range / SHA-256) ----------------

    private fun sha(b: ByteArray) = sha256Hex(b.inputStream())
    private fun outroArquivo(n: Int) = ByteArray(n) { i -> ((i * 7) + 3).toByte() }
    private fun remoto(versao: String = "2026-12-09 10:00", comSha: Boolean = true) =
        MapaRemoto("ne", "NE", "", dados.size.toLong(), versao, if (comSha) sha(dados) else "")

    @Test fun conferidoGravaEtagNaMarca() = runBlocking {
        etag = "\"v1\""
        val parte = File(pasta, "ne.map.parte"); val marca = File(pasta, "ne.map.parte.versao")
        val m = Api.baixarMapaConferido(remoto(), parte, marca, relistar = { fail(); null }) { _, _ -> }
        assertArrayEquals(dados, parte.readBytes())
        assertEquals("2026-12-09 10:00", m.versao)
        assertEquals(MarcaMapa("2026-12-09 10:00", "\"v1\""), lerMarcaMapa(marca.readText()))
    }

    @Test fun retomaComIfRangeEmTodasAsFaixas() = runBlocking {
        etag = "\"v1\""
        val parte = File(pasta, "ne.map.parte"); val marca = File(pasta, "ne.map.parte.versao")
        cortarDepois = 700_000
        try { Api.baixarMapaConferido(remoto(), parte, marca, relistar = { null }) { _, _ -> }; fail() }
        catch (e: ErroServidor) { assertTrue(e.semConexao) }
        val esperadas = pedidosDaRetomada(File(parte.path + ".faixas"))
        cortarDepois = Long.MAX_VALUE
        faixasPedidas.clear(); ifRanges.clear()
        Api.baixarMapaConferido(remoto(), parte, marca, relistar = { fail(); null }) { _, _ -> }
        assertArrayEquals(dados, parte.readBytes())
        assertEquals(esperadas, faixasPedidas.toSet())
        assertTrue(ifRanges.toString(), ifRanges.isNotEmpty() && ifRanges.all { it == "\"v1\"" })
    }

    @Test fun arquivoTrocadoEntreRetomadasRecomecaDoZero() = runBlocking {
        etag = "\"v1\""
        val parte = File(pasta, "ne.map.parte"); val marca = File(pasta, "ne.map.parte.versao")
        cortarDepois = 700_000
        try { Api.baixarMapaConferido(remoto(), parte, marca, relistar = { null }) { _, _ -> }; fail() }
        catch (e: ErroServidor) { assertTrue(e.semConexao) }
        cortarDepois = Long.MAX_VALUE
        // o servidor trocou o arquivo no mesmo minuto: a lista ainda diz a mesma versao
        val velho = remoto()
        dados = outroArquivo(8_500_000); etag = "\"v2\""
        var relistou = 0
        val m = Api.baixarMapaConferido(velho, parte, marca, relistar = { relistou++; remoto() }) { _, _ -> }
        assertEquals(1, relistou)
        assertEquals(8_500_000L, m.bytes)
        assertArrayEquals(dados, parte.readBytes())      // nada do arquivo velho misturado
        assertEquals("\"v2\"", lerMarcaMapa(marca.readText())!!.etag)
    }

    @Test fun arquivoTrocadoNoMeioDasFaixasRecomecaUmaVez() = runBlocking {
        etag = "\"v1\""
        val novo = outroArquivo(9_000_000)
        // a primeira faixa sai do arquivo velho, as outras ja do novo
        antesDeResponder = { n -> if (n == 2) { dados = novo; etag = "\"v2\"" } }
        val parte = File(pasta, "ne.map.parte"); val marca = File(pasta, "ne.map.parte.versao")
        var relistou = 0
        Api.baixarMapaConferido(remoto(), parte, marca, relistar = { relistou++; remoto() }) { _, _ -> }
        assertEquals(1, relistou)
        assertArrayEquals(novo, parte.readBytes())
    }

    @Test fun arquivoMudandoSempreDaErro() = runBlocking {
        etag = "\"v0\""
        antesDeResponder = { n -> etag = "\"v$n\"" }
        val parte = File(pasta, "ne.map.parte"); val marca = File(pasta, "ne.map.parte.versao")
        var relistou = 0
        try {
            Api.baixarMapaConferido(remoto(), parte, marca, relistar = { relistou++; remoto() }) { _, _ -> }
            fail()
        } catch (e: ErroServidor) {
            assertEquals(Api.MSG_MAPA_MUDOU, e.message)
            assertFalse(e.semConexao)
        }
        assertEquals(1, relistou)                        // recomeca uma vez so, sem laco infinito
        assertFalse(parte.exists()); assertFalse(marca.exists())
        assertFalse(File(parte.path + ".faixas").exists())
    }

    @Test fun marcaAntigaSemEtagJogaAParteFora() = runBlocking {
        etag = "\"v1\""
        val parte = File(pasta, "ne.map.parte"); val marca = File(pasta, "ne.map.parte.versao")
        parte.writeBytes(outroArquivo(5_000_000))       // lixo de um download antigo
        marca.writeText("2026-12-09 10:00")              // marca antiga: so a versao
        Api.baixarMapaConferido(remoto(), parte, marca, relistar = { fail(); null }) { _, _ -> }
        assertArrayEquals(dados, parte.readBytes())
        assertTrue(faixasPedidas.toString(), faixasPedidas.any { it.startsWith("bytes=0-") })
    }

    @Test fun shaErradoApagaEAvisa() = runBlocking {
        etag = "\"v1\""
        val parte = File(pasta, "ne.map.parte"); val marca = File(pasta, "ne.map.parte.versao")
        val m = remoto().copy(sha256 = "0".repeat(64))
        try { Api.baixarMapaConferido(m, parte, marca, relistar = { null }) { _, _ -> }; fail() }
        catch (e: ErroServidor) { assertEquals(Api.MSG_MAPA_CORROMPIDO, e.message) }
        assertFalse(parte.exists()); assertFalse(marca.exists())
    }

    @Test fun semShaNaListaNaoConfere() = runBlocking {
        etag = "\"v1\""
        val parte = File(pasta, "ne.map.parte"); val marca = File(pasta, "ne.map.parte.versao")
        Api.baixarMapaConferido(remoto(comSha = false), parte, marca, relistar = { null }) { _, _ -> }
        assertArrayEquals(dados, parte.readBytes())
    }
}
