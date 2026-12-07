package com.waspfiber.app

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Matrix
import android.media.ExifInterface
import android.net.Uri
import android.util.LruCache
import java.io.ByteArrayOutputStream
import java.security.MessageDigest
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/**
 * Imagens anexadas aos equipamentos (M0.35 / B0.86).
 *
 * No diagrama o equipamento guarda so os nomes: "imagens": [{"id", "mini",
 * "nome", "quando", "por"}]. O nome do arquivo e o sha256 do conteudo + .jpg/.png
 * (o mesmo no PC e no servidor): o celular sabe o id antes de enviar, entao
 * sem internet a foto ja entra no diagrama e sobe depois.
 *  - id: a foto (JPG, no maximo 1600 px - tirada no celular pesa ~300 KB)
 *  - mini: PNG de 320 px (o PC nao le JPG, entao a previa e PNG)
 */
data class InfoImagem(val id: String, val mini: String, val nome: String, val quando: String, val por: String) {
    fun json(): org.json.JSONObject = org.json.JSONObject().put("id", id).put("mini", mini).put("nome", nome)
        .put("quando", quando).put("por", por)

    companion object {
        /** lista do servidor / do diagrama ("imagens": [...]); ignora o que nao for id valido */
        fun lista(arr: org.json.JSONArray?): List<InfoImagem> = if (arr == null) emptyList() else
            (0 until arr.length()).mapNotNull { i ->
                val o = arr.optJSONObject(i) ?: return@mapNotNull null
                val id = o.optString("id")
                if (!Imagens.idValido(id)) null
                else InfoImagem(id, o.optString("mini"), o.optString("nome"), o.optString("quando"), o.optString("por"))
            }
    }
}

object Imagens {
    const val LADO_FOTO = 1600
    const val LADO_MINI = 320
    private val ID = Regex("[0-9a-f]{64}\\.(jpg|png)")

    fun idValido(id: String) = ID.matches(id)

    fun tipo(b: ByteArray): String? = when {
        b.size >= 3 && b[0] == 0xFF.toByte() && b[1] == 0xD8.toByte() && b[2] == 0xFF.toByte() -> "jpg"
        b.size >= 8 && b[0] == 0x89.toByte() && b[1] == 'P'.code.toByte() && b[2] == 'N'.code.toByte() &&
            b[3] == 'G'.code.toByte() -> "png"
        else -> null
    }

    fun idDe(b: ByteArray): String? {
        val ext = tipo(b) ?: return null
        val sha = MessageDigest.getInstance("SHA-256").digest(b).joinToString("") { "%02x".format(it) }
        return "$sha.$ext"
    }

    class Preparada(val foto: ByteArray, val mini: ByteArray)

    /** le a foto (camera ou galeria), gira conforme o EXIF, reduz e comprime */
    suspend fun preparar(ctx: Context, uri: Uri): Preparada = withContext(Dispatchers.Default) {
        val cr = ctx.contentResolver
        val limites = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        cr.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, limites) }
        if (limites.outWidth <= 0 || limites.outHeight <= 0) throw IllegalArgumentException("Não é uma imagem.")
        var amostra = 1
        while (maxOf(limites.outWidth, limites.outHeight) / (amostra * 2) >= LADO_FOTO) amostra *= 2
        val bruto = cr.openInputStream(uri)?.use {
            BitmapFactory.decodeStream(it, null, BitmapFactory.Options().apply { inSampleSize = amostra })
        } ?: throw IllegalArgumentException("Não deu para ler a imagem.")
        val giro = try {
            cr.openInputStream(uri)?.use {
                when (ExifInterface(it).getAttributeInt(ExifInterface.TAG_ORIENTATION, ExifInterface.ORIENTATION_NORMAL)) {
                    ExifInterface.ORIENTATION_ROTATE_90 -> 90f
                    ExifInterface.ORIENTATION_ROTATE_180 -> 180f
                    ExifInterface.ORIENTATION_ROTATE_270 -> 270f
                    else -> 0f
                }
            } ?: 0f
        } catch (e: Exception) { 0f }
        val foto = reduzir(bruto, LADO_FOTO, giro)
        val mini = reduzir(foto, LADO_MINI, 0f)
        Preparada(comprimir(foto, Bitmap.CompressFormat.JPEG, 85), comprimir(mini, Bitmap.CompressFormat.PNG, 100))
    }

    private fun reduzir(b: Bitmap, lado: Int, giro: Float): Bitmap {
        val f = minOf(1f, lado.toFloat() / maxOf(b.width, b.height))
        if (f >= 1f && giro == 0f) return b
        val m = Matrix().apply { postScale(f, f); if (giro != 0f) postRotate(giro) }
        return Bitmap.createBitmap(b, 0, 0, b.width, b.height, m, true)
    }

    private fun comprimir(b: Bitmap, formato: Bitmap.CompressFormat, qualidade: Int): ByteArray =
        ByteArrayOutputStream().also { b.compress(formato, qualidade, it) }.toByteArray()

    // ---------------- mostrar ----------------
    private val cache = object : LruCache<String, Bitmap>(24 * 1024 * 1024) {
        override fun sizeOf(key: String, value: Bitmap) = value.byteCount
    }

    /** Bitmap da imagem (do celular ou baixada), reduzido pra caber em `lado` px */
    suspend fun bitmap(id: String, lado: Int): Bitmap? {
        val chave = "$id@$lado"
        cache.get(chave)?.let { return it }
        val bytes = Repo.imagem(id)
        return withContext(Dispatchers.Default) {
            val o = BitmapFactory.Options().apply { inJustDecodeBounds = true }
            BitmapFactory.decodeByteArray(bytes, 0, bytes.size, o)
            var amostra = 1
            while (maxOf(o.outWidth, o.outHeight) / (amostra * 2) >= lado) amostra *= 2
            BitmapFactory.decodeByteArray(bytes, 0, bytes.size, BitmapFactory.Options().apply { inSampleSize = amostra })
                ?.also { cache.put(chave, it) }
        }
    }
}
