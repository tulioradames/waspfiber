package com.waspfiber.app

import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.io.File
import java.net.InetAddress
import java.net.ServerSocket
import java.net.Socket
import java.nio.file.Files

/** M0.41: download do mapa em faixas (4 conexoes), retomando de onde parou. */
class BaixarMapaTest {
    private lateinit var srv: ServerSocket
    private val dados = ByteArray(9_000_000) { i -> ((i * 31) xor (i shr 7)).toByte() }
    private val faixasPedidas = java.util.Collections.synchronizedList(ArrayList<String>())
    @Volatile private var cortarDepois = Long.MAX_VALUE     // simula a conexao caindo
    @Volatile private var soAberta = false                   // simula o servidor antigo (so "bytes=N-")
    private lateinit var pasta: File

    private fun atender(s: Socket) {
        s.use {
            val ent = s.getInputStream().bufferedReader(Charsets.ISO_8859_1)
            var faixa = ""
            while (true) {
                val l: String = ent.readLine() ?: return
                if (l.isEmpty()) break
                if (l.startsWith("Range:", ignoreCase = true)) faixa = l.substringAfter(":").trim()
            }
            faixasPedidas.add(faixa)
            val m = Regex("bytes=(\\d+)-(\\d*)").matchEntire(faixa)
            var ini = 0; var fim = dados.size - 1; var parcial = false
            if (m != null && !(soAberta && m.groupValues[2].isNotEmpty())) {
                ini = m.groupValues[1].toInt()
                if (m.groupValues[2].isNotEmpty()) fim = minOf(m.groupValues[2].toInt(), dados.size - 1)
                parcial = ini > 0 || fim < dados.size - 1
            }
            val n = fim - ini + 1
            val o = s.getOutputStream()
            val cab = (if (parcial) "HTTP/1.1 206 Partial Content\r\n" else "HTTP/1.1 200 OK\r\n") +
                "Content-Length: $n\r\nContent-Range: bytes $ini-$fim/${dados.size}\r\nConnection: close\r\n\r\n"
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

    @Test fun retomaDeOndeParou() = runBlocking {
        val parte = File(pasta, "ne.map.parte")
        cortarDepois = 700_000
        var caiu = false
        try { Api.baixarMapa("ne", parte, dados.size.toLong()) { _, _ -> } } catch (e: ErroServidor) { caiu = e.semConexao }
        assertTrue(caiu)
        val marcas = File(parte.path + ".faixas")
        val feito = Api.feitoDasFaixas(marcas, dados.size.toLong())!!
        assertTrue("feito=$feito", feito in 1L until dados.size.toLong())
        cortarDepois = Long.MAX_VALUE
        faixasPedidas.clear()
        Api.baixarMapa("ne", parte, dados.size.toLong()) { _, _ -> }
        assertArrayEquals(dados, parte.readBytes())
        // nao comecou do zero: nenhuma faixa pedida a partir do inicio de novo
        assertTrue(faixasPedidas.toString(), faixasPedidas.none { it.startsWith("bytes=0-") })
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
}
