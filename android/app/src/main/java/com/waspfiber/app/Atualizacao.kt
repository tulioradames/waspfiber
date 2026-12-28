package com.waspfiber.app

import androidx.compose.material3.Button
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.core.content.FileProvider
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.io.File
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest

/** M0.33: versao nova anunciada pelo servidor (GET /api/versao). */
data class VersaoNova(val versao: String, val codigo: Int, val url: String, val tamanho: Long,
                      val sha256: String, val notas: List<String>, val arquivo: String)

/**
 * Atualizacao automatica do app: ao abrir, pergunta ao servidor se ha APK
 * mais novo (versionCode maior). Se houver, mostra o aviso; "Atualizar" baixa
 * (retoma se cair), confere o SHA-256 e abre o instalador do Android - a
 * pessoa so confirma. O APK tem que ser assinado com a mesma chave.
 */
object Atualizacao {
    var nova by mutableStateOf<VersaoNova?>(null)
        private set
    /** -1 = nao esta baixando; 0..1 = andamento */
    var progresso by mutableStateOf(-1f)
        private set
    var erro by mutableStateOf("")
        private set
    private var conferido = false

    private fun prefs(ctx: Context) = ctx.getSharedPreferences("waspfiber", Context.MODE_PRIVATE)

    /** M1.6: url do APK - absoluta (https://) vale como veio; relativa vai pro servidor do app */
    fun urlDoApk(servidor: String, url: String): String =
        if (url.startsWith("https://", ignoreCase = true)) url
        else servidor.trimEnd('/') + "/" + url.trimStart('/')

    /** M1.6: o download em andamento (pra poder cancelar) */
    private var tarefa: Job? = null

    /** Le a resposta do servidor; null se nao ha versao mais nova que [codigoAtual]. */
    fun interpretar(json: JSONObject, codigoAtual: Int): VersaoNova? {
        val a = json.optJSONObject("android") ?: return null
        val codigo = a.optInt("version_code", 0)
        val url = a.optString("url")
        val sha = a.optString("sha256")
        if (codigo <= codigoAtual || url.isBlank() || sha.length != 64) return null
        val notas = a.optString("notas").lines().map { it.trim(' ', '-', '*', '\t') }.filter { it.isNotBlank() }
        return VersaoNova(a.optString("versao"), codigo, url, a.optLong("tamanho", 0L), sha.lowercase(),
                          notas, a.optString("arquivo").ifBlank { "WaspFiber.apk" })
    }

    /** Pergunta ao servidor (uma vez por abertura do app). Sem internet: fica quieto. */
    suspend fun verificar(ctx: Context) {
        if (conferido) return
        val json = try { Api.versao() } catch (e: ErroServidor) { return }
        conferido = true
        val v = interpretar(json, BuildConfig.VERSION_CODE) ?: return
        if (prefs(ctx).getInt("pular_versao", 0) == v.codigo) return
        nova = v
    }

    fun depois() { if (progresso < 0f) { nova = null; erro = "" } }

    fun pular(ctx: Context) {
        nova?.let { prefs(ctx).edit().putInt("pular_versao", it.codigo).apply() }
        depois()
    }

    /** O Android 8+ pede licenca pra este app instalar outros (uma vez so). */
    fun podeInstalar(ctx: Context) =
        Build.VERSION.SDK_INT < Build.VERSION_CODES.O || ctx.packageManager.canRequestPackageInstalls()

    fun pedirLicenca(ctx: Context) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            ctx.startActivity(Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                                     Uri.parse("package:" + ctx.packageName))
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        }
    }

    private fun pasta(ctx: Context) = File(ctx.cacheDir, "atualizacao").apply { mkdirs() }

    private fun sha256(arquivo: File): String {
        val md = MessageDigest.getInstance("SHA-256")
        arquivo.inputStream().use { entrada ->
            val buf = ByteArray(1 shl 16)
            while (true) {
                val n = entrada.read(buf)
                if (n < 0) break
                md.update(buf, 0, n)
            }
        }
        return md.digest().joinToString("") { "%02x".format(it) }
    }

    /** Baixa (retomando o que ja veio) e devolve o APK conferido. */
    suspend fun baixar(ctx: Context, v: VersaoNova): File = withContext(Dispatchers.IO) {
        val final = File(pasta(ctx), v.arquivo.replace(Regex("[^A-Za-z0-9._-]"), "_"))
        if (final.exists() && sha256(final) == v.sha256) return@withContext final
        // apaga APKs de versoes antigas
        pasta(ctx).listFiles()?.filter { !it.name.startsWith(final.name) }?.forEach { it.delete() }
        val parcial = File(final.path + ".parcial")
        var inicio = if (parcial.exists()) parcial.length() else 0L
        if (v.tamanho in 1..inicio) { parcial.delete(); inicio = 0L }
        val conexao = try {
            URL(urlDoApk(Api.servidor, v.url)).openConnection() as HttpURLConnection
        } catch (e: IOException) {
            throw ErroServidor("Sem conexão com o WaspFiber.", semConexao = true)
        }
        try {
            conexao.connectTimeout = 20000
            conexao.readTimeout = 30000
            if (inicio > 0) conexao.setRequestProperty("Range", "bytes=$inicio-")
            val status = conexao.responseCode
            if (status !in 200..299) throw ErroServidor("O servidor respondeu $status.", status)
            if (inicio > 0 && status != 206) inicio = 0L
            var feito = inicio
            val total = if (v.tamanho > 0) v.tamanho else feito + conexao.contentLengthLong
            java.io.FileOutputStream(parcial, inicio > 0).use { saida ->
                conexao.inputStream.use { entrada ->
                    val buf = ByteArray(1 shl 16)
                    while (true) {
                        ensureActive()          // M1.6: cancelar para o download (o parcial fica pra continuar)
                        val n = entrada.read(buf)
                        if (n < 0) break
                        saida.write(buf, 0, n)
                        feito += n
                        if (total > 0) {
                            val p = (feito.toFloat() / total).coerceIn(0f, 1f)
                            withContext(Dispatchers.Main) { progresso = p }
                        }
                    }
                }
            }
        } catch (e: ErroServidor) {
            throw e
        } catch (e: IOException) {
            throw ErroServidor("O download parou. Toque em Atualizar de novo: ele continua de onde parou.",
                               semConexao = true)
        } finally {
            conexao.disconnect()
        }
        if (sha256(parcial) != v.sha256) {
            parcial.delete()
            throw ErroServidor("O arquivo baixado não confere. Tente de novo.")
        }
        if (!parcial.renameTo(final)) throw ErroServidor("Não consegui guardar o arquivo baixado.")
        final
    }

    /** Abre o instalador do Android com o APK baixado. */
    fun instalar(ctx: Context, apk: File) {
        val uri = FileProvider.getUriForFile(ctx, ctx.packageName + ".arquivos", apk)
        ctx.startActivity(Intent(Intent.ACTION_VIEW)
            .setDataAndType(uri, "application/vnd.android.package-archive")
            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK))
    }

    suspend fun atualizar(ctx: Context) {
        val v = nova ?: return
        if (progresso >= 0f) return
        if (!podeInstalar(ctx)) {
            erro = "Permita que o WaspFiber instale a atualização e toque em Atualizar de novo."
            pedirLicenca(ctx)
            return
        }
        erro = ""
        progresso = 0f
        tarefa = kotlinx.coroutines.currentCoroutineContext()[Job]
        try {
            val apk = baixar(ctx, v)
            progresso = -1f
            instalar(ctx, apk)
        } catch (e: ErroServidor) {
            progresso = -1f
            erro = e.message ?: "Erro ao baixar."
        } catch (e: kotlinx.coroutines.CancellationException) {
            progresso = -1f              // M1.6: cancelado (ou a tela saiu)
            throw e
        } finally {
            tarefa = null
        }
    }

    /** M1.6: para o download do APK (o que ja veio fica pra continuar depois) */
    fun cancelar() { tarefa?.cancel(); progresso = -1f }
}

/** O aviso de versao nova (fica por cima de qualquer tela). */
@Composable
fun AvisoAtualizacao() {
    val v = Atualizacao.nova ?: return
    val ctx = LocalContext.current
    val escopo = rememberCoroutineScope()
    val baixando = Atualizacao.progresso >= 0f
    AlertDialog(
        onDismissRequest = { Atualizacao.depois() },
        title = { Text("Versão nova: ${v.versao}") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Text("Você usa a ${BuildConfig.VERSION_NAME}. Download de %.1f MB."
                         .format(v.tamanho / 1048576.0),
                     style = MaterialTheme.typography.bodyMedium)
                if (v.notas.isNotEmpty()) {
                    Text("Novidades:", style = MaterialTheme.typography.labelLarge,
                         modifier = Modifier.padding(top = 4.dp))
                    v.notas.take(8).forEach { Text("•  $it", style = MaterialTheme.typography.bodyMedium) }
                }
                if (baixando) {
                    LinearProgressIndicator(progress = { Atualizacao.progresso },
                                            modifier = Modifier.fillMaxWidth().padding(top = 8.dp))
                    Text("Baixando... ${(Atualizacao.progresso * 100).toInt()}%",
                         style = MaterialTheme.typography.bodySmall)
                }
                if (Atualizacao.erro.isNotBlank()) {
                    Text(Atualizacao.erro, color = MaterialTheme.colorScheme.error,
                         style = MaterialTheme.typography.bodySmall)
                }
                if (!baixando) {
                    TextButton(onClick = { Atualizacao.pular(ctx) },
                               modifier = Modifier.padding(top = 2.dp)) { Text("Pular esta versão") }
                }
            }
        },
        confirmButton = {
            Button(shape = MaterialTheme.shapes.extraSmall, enabled = !baixando,
                       onClick = { escopo.launch { Atualizacao.atualizar(ctx) } }) { Text("Atualizar") }
        },
        dismissButton = {
            if (!baixando) TextButton(onClick = { Atualizacao.depois() }) { Text("Agora não") }
            else TextButton(onClick = { Atualizacao.cancelar() }) { Text("Cancelar") }
        },
    )
}
