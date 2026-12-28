package com.waspfiber.app

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.Path
import android.location.Location
import android.location.LocationListener
import android.location.LocationManager
import android.os.Bundle
import android.os.Looper
import android.os.SystemClock
import androidx.core.content.ContextCompat
import org.osmdroid.tileprovider.tilesource.OnlineTileSourceBase
import org.osmdroid.tileprovider.tilesource.TileSourceFactory
import org.osmdroid.util.MapTileIndex

// ---------------- sessao lembrada (token e e-mail; nunca a senha) ----------------
object Preferencias {
    private fun prefs(ctx: Context) = ctx.getSharedPreferences("waspfiber", Context.MODE_PRIVATE)

    fun sessao(ctx: Context): Sessao? {
        val p = prefs(ctx)
        val token = tokenGuardado(ctx) ?: return null
        return Sessao(token, p.getString("email", "")!!, p.getString("nome", "")!!,
                      p.getString("papel", "usuario")!!, p.getString("empresa", "")!!,
                      p.getString("empresa_nome", "")!!)
    }

    fun guardar(ctx: Context, s: Sessao) {
        val e = prefs(ctx).edit().putString("email", s.email)
            .putString("nome", s.nome).putString("papel", s.papel)
            .putString("empresa", s.empresa).putString("empresa_nome", s.empresaNome)
        guardarToken(e, s.token)
        e.apply()
    }

    fun esquecerToken(ctx: Context) = prefs(ctx).edit().remove("token").remove("token_cifrado").apply()

    // M1.6: o token fica cifrado (AES-GCM com chave do Android Keystore, que nao sai do
    // aparelho). O token antigo em texto e migrado na primeira leitura.
    private fun tokenGuardado(ctx: Context): String? {
        val p = prefs(ctx)
        p.getString("token_cifrado", null)?.let { c ->
            return Cofre.abrir(c)          // chave perdida (ex.: backup restaurado): entra de novo
        }
        val claro = p.getString("token", null) ?: return null
        val e = p.edit()
        guardarToken(e, claro)
        e.apply()
        return claro
    }

    private fun guardarToken(e: android.content.SharedPreferences.Editor, token: String) {
        val c = Cofre.fechar(token)
        // sem Keystore funcionando (aparelho com defeito): fica como antes, pra nao travar o login
        if (c != null) e.putString("token_cifrado", c).remove("token")
        else e.putString("token", token).remove("token_cifrado")
    }

    /** token de dispositivo do servidor: fica mesmo depois de sair da conta */
    fun dispositivo(ctx: Context): String? = prefs(ctx).getString("dispositivo", null)
    fun guardarDispositivo(ctx: Context, token: String?) {
        if (!token.isNullOrEmpty()) prefs(ctx).edit().putString("dispositivo", token).apply()
    }

    fun ultimoEmail(ctx: Context): String = prefs(ctx).getString("email", "") ?: ""

    fun fonteMapa(ctx: Context): String = prefs(ctx).getString("fonte", "mapa") ?: "mapa"
    fun guardarFonteMapa(ctx: Context, fonte: String) =
        prefs(ctx).edit().putString("fonte", fonte).apply()

    /** M0.18: o aviso de cima das portas, depois de fechado, nao volta */
    fun dicaPortasFechada(ctx: Context) = prefs(ctx).getBoolean("dica_portas_fechada", false)
    fun fecharDicaPortas(ctx: Context) = prefs(ctx).edit().putBoolean("dica_portas_fechada", true).apply()
}

/** M1.6: cifra textos pequenos com uma chave AES do Android Keystore (AES/GCM). */
object Cofre {
    private const val APELIDO = "waspfiber_token"
    private const val LOJA = "AndroidKeyStore"

    private fun chave(): javax.crypto.SecretKey {
        val ks = java.security.KeyStore.getInstance(LOJA).apply { load(null) }
        (ks.getKey(APELIDO, null) as? javax.crypto.SecretKey)?.let { return it }
        val g = javax.crypto.KeyGenerator.getInstance(android.security.keystore.KeyProperties.KEY_ALGORITHM_AES, LOJA)
        g.init(android.security.keystore.KeyGenParameterSpec.Builder(APELIDO,
                android.security.keystore.KeyProperties.PURPOSE_ENCRYPT or android.security.keystore.KeyProperties.PURPOSE_DECRYPT)
            .setBlockModes(android.security.keystore.KeyProperties.BLOCK_MODE_GCM)
            .setEncryptionPaddings(android.security.keystore.KeyProperties.ENCRYPTION_PADDING_NONE)
            .setKeySize(256)
            .build())
        return g.generateKey()
    }

    /** base64(iv + cifrado); null se o Keystore falhar */
    fun fechar(texto: String): String? = try {
        val c = javax.crypto.Cipher.getInstance("AES/GCM/NoPadding")
        c.init(javax.crypto.Cipher.ENCRYPT_MODE, chave())
        val iv = c.iv
        val dados = c.doFinal(texto.toByteArray(Charsets.UTF_8))
        android.util.Base64.encodeToString(byteArrayOf(iv.size.toByte()) + iv + dados, android.util.Base64.NO_WRAP)
    } catch (e: Exception) { null }

    fun abrir(guardado: String): String? = try {
        val b = android.util.Base64.decode(guardado, android.util.Base64.NO_WRAP)
        val n = b[0].toInt()
        val c = javax.crypto.Cipher.getInstance("AES/GCM/NoPadding")
        c.init(javax.crypto.Cipher.DECRYPT_MODE, chave(), javax.crypto.spec.GCMParameterSpec(128, b, 1, n))
        String(c.doFinal(b, 1 + n, b.size - 1 - n), Charsets.UTF_8)
    } catch (e: Exception) { null }
}

// ---------------- GPS ----------------
/** Ha quanto tempo (ms) o GPS fez esta leitura. Usa o relogio do aparelho desde o boot,
 *  que nao depende da hora certa nem de internet. */
fun Location.idadeMs(): Long = (SystemClock.elapsedRealtimeNanos() - elapsedRealtimeNanos) / 1_000_000

/** M1.5: leitura com mais que isso nao e "onde estou agora" (o Android guarda a ultima
 *  posicao conhecida por horas, as vezes de outra cidade). */
const val GPS_VALIDO_MS = 5000L

/** Ouve o GPS (e a rede, que acha mais rapido) e entrega cada posicao nova.
 *  Chamar parar() ao sair da tela. */
class Gps(private val ctx: Context, private val aoReceber: (Location) -> Unit) {
    private val gerente = ctx.getSystemService(Context.LOCATION_SERVICE) as LocationManager
    private val ouvinte = object : LocationListener {
        override fun onLocationChanged(local: Location) = aoReceber(local)
        @Deprecated("API antiga") override fun onStatusChanged(p: String?, s: Int, e: Bundle?) {}
        override fun onProviderEnabled(provider: String) {}
        override fun onProviderDisabled(provider: String) {}
    }

    @SuppressLint("MissingPermission")
    fun comecar(): Boolean {
        var algum = false
        for (prov in listOf(LocationManager.GPS_PROVIDER, LocationManager.NETWORK_PROVIDER)) {
            try {
                if (gerente.isProviderEnabled(prov)) {
                    gerente.requestLocationUpdates(prov, 1000L, 0f, ouvinte, Looper.getMainLooper())
                    gerente.getLastKnownLocation(prov)?.takeIf { it.idadeMs() <= GPS_VALIDO_MS }?.let(aoReceber)
                    algum = true
                }
            } catch (_: SecurityException) {
            } catch (_: IllegalArgumentException) {
            }
        }
        return algum
    }

    fun parar() = try { gerente.removeUpdates(ouvinte) } catch (_: Exception) { }

    fun ligado(): Boolean = try {
        gerente.isProviderEnabled(LocationManager.GPS_PROVIDER) ||
            gerente.isProviderEnabled(LocationManager.NETWORK_PROVIDER)
    } catch (_: Exception) { false }
}

// ---------------- mapa ----------------
/** Satelite da Esri (o mesmo do programa de PC). O tile da Esri e z/y/x. */
object SateliteEsri : OnlineTileSourceBase(
    "EsriSatelite", 0, 18, 256, ".jpg",
    arrayOf("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/"),
    "Imagens © Esri, Maxar, Earthstar Geographics") {
    override fun getTileURLString(indice: Long): String =
        baseUrl + MapTileIndex.getZoom(indice) + "/" + MapTileIndex.getY(indice) + "/" +
            MapTileIndex.getX(indice)
}

fun fonteDeTiles(nome: String) = if (nome == "satelite") SateliteEsri else TileSourceFactory.MAPNIK

/** Cor e icone de cada tipo (os mesmos do programa de PC). */
object Tipos {
    private val cores = mapOf("POP" to 0xFF406695.toInt(), "CEO" to 0xFF925A23.toInt(),
                              "CTO" to 0xFF236E62.toInt(), "RESERVA" to 0xFF6A4C9C.toInt(),
                              "FALHA" to 0xFFB3362F.toInt(), "POSTE" to 0xFF5B6470.toInt())
    private val coresEscuras = mapOf("POP" to 0xFFA3BDE4.toInt(), "CEO" to 0xFFE0B17D.toInt(),
                                     "CTO" to 0xFF8CCAB8.toInt(), "RESERVA" to 0xFFC4B1E6.toInt(),
                                     "FALHA" to 0xFFF2A199.toInt(), "POSTE" to 0xFFB8C0CA.toInt())
    val icones = mapOf("POP" to R.drawable.ic_local_pop, "CEO" to R.drawable.ic_local_ceo,
                       "CTO" to R.drawable.ic_local_cto, "RESERVA" to R.drawable.ic_local_reserva,
                       "FALHA" to R.drawable.ic_local_falha, "POSTE" to R.drawable.ic_local_poste)
    /** M0.37: todos os itens do mapa; Reserva Tecnica, Falha e Poste (M1.5) nao tem diagrama de fusao */
    val todos = listOf("POP", "CEO", "CTO", "RESERVA", "FALHA", "POSTE")
    val semDiagrama = setOf("RESERVA", "FALHA", "POSTE")
    /** M1.5: o que pode ficar preso num poste (a localizacao passa a ser a do poste) */
    val noPoste = setOf("CEO", "CTO", "RESERVA")
    private val rotulos = mapOf("RESERVA" to "Reserva Técnica", "FALHA" to "Falha", "POSTE" to "Poste")
    private val prefixos = mapOf("RESERVA" to "Reserva", "FALHA" to "Falha", "POSTE" to "Poste")
    fun rotulo(tipo: String) = rotulos[tipo] ?: tipo
    fun prefixoNome(tipo: String) = prefixos[tipo] ?: tipo
    private const val CONTORNO_CLARO = 0xFFF8FBFA.toInt()
    private const val VERDE_MAPA = 0xFF236E62.toInt()
    private const val CONTORNO_MAPA = 0xFF243530.toInt()

    fun corDoTipo(tipo: String, claro: Boolean) =
        (if (claro) cores else coresEscuras)[tipo]
            ?: if (claro) 0xFF526560.toInt() else 0xFFA4B2AC.toInt()

    /** M1.6: os pinos ja desenhados, por (tipo, escolhido, quantidade, tema, densidade):
     *  antes cada local ganhava um bitmap 52dp novo a cada mudanca do mapa */
    private val pinos by lazy {
        object : android.util.LruCache<String, Bitmap>(8 * 1024 * 1024) {
            override fun sizeOf(chave: String, b: Bitmap) = b.byteCount
        }
    }

    /** O próprio ícone do equipamento fica centralizado na coordenada (bitmap compartilhado: nao alterar). */
    fun marcador(ctx: Context, tipo: String, escolhido: Boolean, qtd: Int = 0): Bitmap {
        val q = qtd.coerceIn(0, 100)                         // 100+ desenha "99+" igual
        val chave = chavePino(tipo, escolhido, q, Tema.sol, ctx.resources.displayMetrics.density)
        pinos.get(chave)?.let { return it }
        return desenharMarcador(ctx, tipo, escolhido, q).also { pinos.put(chave, it) }
    }

    fun chavePino(tipo: String, escolhido: Boolean, qtd: Int, sol: Boolean, densidade: Float) =
        "$tipo|$escolhido|$qtd|$sol|$densidade"

    private fun desenharMarcador(ctx: Context, tipo: String, escolhido: Boolean, qtd: Int): Bitmap {
        val d = ctx.resources.displayMetrics.density
        val lado = (52 * d).toInt()
        val bmp = Bitmap.createBitmap(lado, lado, Bitmap.Config.ARGB_8888)
        val c = Canvas(bmp)
        val centro = lado / 2f
        val cor = cores[tipo] ?: VERDE_MAPA
        val icone = icones[tipo]?.let { ContextCompat.getDrawable(ctx, it)?.mutate() }
        if (icone == null) {
            val tinta = Paint(Paint.ANTI_ALIAS_FLAG).apply {
                style = Paint.Style.STROKE
                color = CONTORNO_CLARO
                strokeWidth = 4f * d
            }
            c.drawCircle(centro, centro, 5f * d, tinta)
            tinta.color = cor
            tinta.strokeWidth = 2f * d
            c.drawCircle(centro, centro, 5f * d, tinta)
        } else {
            // W1.0: o mesmo pino da versao web - quadrado na cor do tipo, borda branca,
            // sombra, icone branco pequeno no meio; escolhido = maior com borda dourada
            val meio = (if (escolhido) 19f else 16.5f) * d
            val margemFundo = centro - meio
            val limiteFundo = lado - margemFundo
            val canto = 8.5f * d
            val sombra = Paint(Paint.ANTI_ALIAS_FLAG).apply {
                color = if (escolhido) 0x8CFFD166.toInt() else 0x40000000
                maskFilter = android.graphics.BlurMaskFilter((if (escolhido) 4f else 3f) * d,
                                                             android.graphics.BlurMaskFilter.Blur.NORMAL)
            }
            val ds = if (escolhido) 0f else 1f * d
            c.drawRoundRect(margemFundo, margemFundo + ds, limiteFundo, limiteFundo + ds, canto, canto, sombra)
            val tinta = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = cor }
            c.drawRoundRect(margemFundo, margemFundo, limiteFundo, limiteFundo, canto, canto, tinta)
            tinta.style = Paint.Style.STROKE
            tinta.color = if (escolhido) 0xFFFFD166.toInt() else CONTORNO_CLARO
            tinta.strokeWidth = 2f * d
            val b = 1f * d
            c.drawRoundRect(margemFundo + b, margemFundo + b, limiteFundo - b, limiteFundo - b, canto - b, canto - b, tinta)

            val raio = (if (escolhido) 10.5f else 9f) * d
            val margem = (centro - raio).toInt()
            icone.setBounds(margem, margem, lado - margem, lado - margem)
            icone.setTint(CONTORNO_CLARO)
            icone.draw(c)
            if (qtd > 0) {
                // M1.5: poste com equipamentos - bolinha com a quantidade no canto
                val r = 9f * d
                val bx = limiteFundo - 2f * d; val by = margemFundo + 2f * d
                val bola = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = 0xFFE2702A.toInt() }
                c.drawCircle(bx, by, r, bola)
                bola.style = Paint.Style.STROKE; bola.color = CONTORNO_CLARO; bola.strokeWidth = 1.5f * d
                c.drawCircle(bx, by, r, bola)
                val txt = Paint(Paint.ANTI_ALIAS_FLAG).apply {
                    color = 0xFFFFFFFF.toInt(); textSize = 11f * d; textAlign = Paint.Align.CENTER
                    typeface = android.graphics.Typeface.DEFAULT_BOLD
                }
                c.drawText(if (qtd < 100) qtd.toString() else "99+", bx, by - (txt.descent() + txt.ascent()) / 2, txt)
            }
        }
        return bmp
    }

    /** Poste ou esquina na rota do cabo. */
    fun ponto(ctx: Context): Bitmap {
        val d = ctx.resources.displayMetrics.density
        val lado = (12 * d).toInt()
        val bmp = Bitmap.createBitmap(lado, lado, Bitmap.Config.ARGB_8888)
        val c = Canvas(bmp)
        val centro = lado / 2f
        val tinta = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = CONTORNO_MAPA }
        c.drawCircle(centro, centro, 4.5f * d, tinta)
        tinta.color = CONTORNO_CLARO
        c.drawCircle(centro, centro, 3.25f * d, tinta)
        return bmp
    }

    /** Posição do técnico e rumo, com a mesma borda clara dos pinos. */
    fun posicao(ctx: Context, comRumo: Boolean): Bitmap {
        val d = ctx.resources.displayMetrics.density
        val lado = (28 * d).toInt()
        val bmp = Bitmap.createBitmap(lado, lado, Bitmap.Config.ARGB_8888)
        val c = Canvas(bmp)
        val centro = lado / 2f
        val tinta = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = CONTORNO_CLARO }
        if (comRumo) {
            val rumo = Path().apply {
                moveTo(centro, centro - 10f * d)
                lineTo(centro + 8f * d, centro + 8f * d)
                lineTo(centro, centro + 5f * d)
                lineTo(centro - 8f * d, centro + 8f * d)
                close()
            }
            tinta.style = Paint.Style.STROKE
            tinta.strokeWidth = 3f * d
            tinta.strokeJoin = Paint.Join.ROUND
            c.drawPath(rumo, tinta)
            tinta.style = Paint.Style.FILL
            tinta.color = VERDE_MAPA
            c.drawPath(rumo, tinta)
        } else {
            c.drawCircle(centro, centro, 8f * d, tinta)
            tinta.color = VERDE_MAPA
            c.drawCircle(centro, centro, 5.75f * d, tinta)
        }
        return bmp
    }
}
