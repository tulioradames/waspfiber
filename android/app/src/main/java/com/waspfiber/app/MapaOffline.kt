package com.waspfiber.app

import android.content.Context
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONObject
import org.osmdroid.mapsforge.MapsForgeTileProvider
import org.osmdroid.mapsforge.MapsForgeTileSource
import org.osmdroid.tileprovider.MapTileProviderBasic
import org.osmdroid.tileprovider.util.SimpleRegisterReceiver
import org.osmdroid.views.MapView
import java.io.File

/** sha256: hex minusculo do arquivo; vazio enquanto o servidor ainda calcula (ai nao confere) */
data class MapaRemoto(val id: String, val titulo: String, val descricao: String, val bytes: Long, val versao: String,
                      val sha256: String = "")

/**
 * Mapa de ruas sem internet (M0.9): o app baixa UMA VEZ do servidor WaspFiber
 * um arquivo Mapsforge (dados do OpenStreetMap, (c) colaboradores do
 * OpenStreetMap, licenca ODbL) e o proprio celular desenha as ruas em qualquer
 * zoom, sem internet. O download continua de onde parou se a rede cair.
 * O satelite continua vindo da internet (a Esri nao permite guardar).
 */
object MapaOffline {
    var instalados by mutableStateOf<Map<String, String>>(emptyMap())   // id -> versao
        private set
    var baixando by mutableStateOf<String?>(null)
    var progresso by mutableFloatStateOf(0f)
    var erro by mutableStateOf("")
    /** de qual mapa e o erro (o erro aparece no cartao dele mesmo sem parte baixada) */
    var erroId by mutableStateOf<String?>(null)
    /** M0.13: o celular tem internet? (com rede usa o mapa online; sem rede, o baixado) */
    var comRede by mutableStateOf(true)
        private set
    private val aplicado = java.util.WeakHashMap<MapView, String>()
    private var tarefa: Job? = null
    private var pasta: File? = null

    private fun dir(ctx: Context) = (pasta ?: File(ctx.filesDir, "mapas").also { it.mkdirs(); pasta = it })
    private fun meta(ctx: Context) = File(dir(ctx), "instalados.json")

    /** le o que ja esta no celular (chamar ao abrir o app) */
    fun carregar(ctx: Context) {
        val j = try { JSONObject(meta(ctx).readText()) } catch (e: Exception) { JSONObject() }
        instalados = j.keys().asSequence().filter { File(dir(ctx), "$it.map").exists() }.associateWith { j.optString(it) }
    }

    private fun arquivos(ctx: Context) = instalados.keys.map { File(dir(ctx), "$it.map") }.filter { it.exists() }

    private fun temInternet(cm: ConnectivityManager): Boolean {
        val cap = cm.getNetworkCapabilities(cm.activeNetwork) ?: return false
        // M1.6: Wi-Fi com portal de login (sem acesso de verdade) usa o mapa baixado. Nao exige
        // VALIDATED: redes que bloqueiam a checagem do Google ficariam sempre sem mapa online
        return cap.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET) &&
            !cap.hasCapability(NetworkCapabilities.NET_CAPABILITY_CAPTIVE_PORTAL)
    }

    /** M1.6: o ouvinte da rede registrado (pra tirar quando a Activity acaba) */
    private var ouvinte: ConnectivityManager.NetworkCallback? = null

    /** acompanha a rede do celular (chamar uma vez, ao abrir o app) */
    fun vigiarRede(ctx: Context) {
        val cm = ctx.getSystemService(Context.CONNECTIVITY_SERVICE) as ConnectivityManager
        val principal = android.os.Handler(android.os.Looper.getMainLooper())
        comRede = temInternet(cm)
        val atualizar = { principal.post {
            val antes = comRede
            comRede = temInternet(cm)
            // M0.19: a internet voltou de fato (rede com acesso): confere o servidor e tira a faixa
            if (!antes && comRede) Repo.aoVoltarRede()
        }; Unit }
        pararDeVigiar(ctx)
        val o = object : ConnectivityManager.NetworkCallback() {
            override fun onAvailable(network: android.net.Network) = atualizar()
            override fun onLost(network: android.net.Network) { principal.post { comRede = false } }
            override fun onCapabilitiesChanged(network: android.net.Network, c: NetworkCapabilities) = atualizar()
        }
        cm.registerDefaultNetworkCallback(o)
        ouvinte = o
    }

    /** M1.6: tira o ouvinte da rede (chamar no onDestroy da Activity) */
    fun pararDeVigiar(ctx: Context) {
        val o = ouvinte ?: return
        ouvinte = null
        val cm = ctx.getSystemService(Context.CONNECTIVITY_SERVICE) as ConnectivityManager
        try { cm.unregisterNetworkCallback(o) } catch (_: IllegalArgumentException) { }
    }

    /** o mapa da tela vem do arquivo baixado? (so sem rede e com o mapa no celular) */
    fun usandoBaixado(ctx: Context) = !comRede && arquivos(ctx).isNotEmpty()

    fun noWifi(ctx: Context): Boolean {
        val cm = ctx.getSystemService(Context.CONNECTIVITY_SERVICE) as ConnectivityManager
        val cap = cm.getNetworkCapabilities(cm.activeNetwork) ?: return false
        return cap.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) || cap.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET)
    }

    fun baixar(ctx: Context, m: MapaRemoto) {
        if (baixando != null) return
        baixando = m.id; erro = ""; erroId = m.id; progresso = 0f
        val app = ctx.applicationContext
        tarefa = Repo.escopo.launch {
            val parte = File(dir(app), "${m.id}.map.parte")
            val marca = File(dir(app), "${m.id}.map.parte.versao")
            try {
                // so continua a parte do mesmo arquivo (versao + ETag); confere o SHA-256 no fim
                val baixado = Api.baixarMapaConferido(m, parte, marca) { feito, total ->
                    val p = if (total > 0) feito.toFloat() / total else 0f
                    launch(Dispatchers.Main) { progresso = p }
                }
                val alvo = File(dir(app), "${m.id}.map")
                withContext(Dispatchers.Main) {
                    alvo.delete(); parte.renameTo(alvo); marca.delete()
                    val j = try { JSONObject(meta(app).readText()) } catch (e: Exception) { JSONObject() }
                    meta(app).writeText(j.put(m.id, baixado.versao).toString())
                    carregar(app)
                }
            } catch (e: ErroServidor) {
                withContext(Dispatchers.Main) {
                    erro = if (e.semConexao) "A conexão caiu. Toque em Baixar de novo: continua de onde parou." else (e.message ?: "Erro")
                }
            } catch (e: kotlinx.coroutines.CancellationException) {
                throw e
            } catch (e: Exception) {
                withContext(Dispatchers.Main) { erro = "Não foi possível gravar o mapa (espaço no celular?)." }
            } finally {
                withContext(Dispatchers.Main + kotlinx.coroutines.NonCancellable) { baixando = null }
            }
        }
    }

    fun cancelar() { tarefa?.cancel() }

    fun apagar(ctx: Context, id: String) {
        File(dir(ctx), "$id.map").delete()
        File(dir(ctx), "$id.map.parte").delete()
        File(dir(ctx), "$id.map.parte.faixas").delete()
        File(dir(ctx), "$id.map.parte.versao").delete()
        val j = try { JSONObject(meta(ctx).readText()) } catch (e: Exception) { JSONObject() }
        j.remove(id); meta(ctx).writeText(j.toString())
        carregar(ctx)
    }

    fun bytesNoCelular(ctx: Context, id: String) = File(dir(ctx), "$id.map").takeIf { it.exists() }?.length() ?: 0L
    fun bytesParte(ctx: Context, id: String): Long {
        val parte = File(dir(ctx), "$id.map.parte")
        if (!parte.exists()) return 0L
        // M0.41: em faixas o arquivo ja nasce do tamanho final; o que chegou esta em .faixas
        return Api.feitoDasFaixas(File(parte.path + ".faixas"), parte.length()) ?: parte.length()
    }

    /**
     * Poe no MapView o mapa certo (M0.13): com internet, o mapa online escolhido
     * ("mapa" = ruas, "satelite" = Esri); sem internet, as ruas do mapa baixado
     * (o satelite nao funciona sem rede). Chamar de novo quando a rede mudar.
     */
    fun aplicar(mapa: MapView, ctx: Context, fonte: String) {
        val fs = arquivos(ctx)
        // M0.18: o mapa baixado usa o estilo proprio do WaspFiber (limpo, sem
        // icones), escuro no tema normal e claro no Modo Sol
        val estilo = if (Tema.sol) "claro" else "escuro"
        val modo = if (!comRede && fs.isNotEmpty()) "baixado-$estilo" else fonte
        if (aplicado[mapa] == modo) return
        aplicado[mapa] = modo
        if (modo.startsWith("baixado")) {
            val tema = try {
                org.mapsforge.map.android.rendertheme.AssetsRenderTheme(ctx.assets, "mapa/", "waspfiber_$estilo.xml")
            } catch (e: Exception) { null }
            val origem = MapsForgeTileSource.createFromFiles(fs.toTypedArray(), tema, "waspfiber5_$estilo")
            origem.setUserScaleFactor(0.7f)
            mapa.setTileProvider(MapsForgeTileProvider(SimpleRegisterReceiver(ctx), origem, null))
            mapa.maxZoomLevel = 21.0
        } else {
            mapa.setTileProvider(MapTileProviderBasic(ctx, fonteDeTiles(fonte)))
            mapa.maxZoomLevel = if (fonte == "satelite") 18.0 else 19.0
        }
        if (mapa.zoomLevelDouble > mapa.maxZoomLevel) mapa.controller.setZoom(mapa.maxZoomLevel)
        mapa.invalidate()
    }
}

fun formatarBytes(b: Long): String = when {
    b >= 1_000_000_000 -> "%.1f GB".format(java.util.Locale.US, b / 1e9).replace(".", ",")
    b >= 1_000_000 -> "%.0f MB".format(java.util.Locale.US, b / 1e6)
    else -> "%.0f KB".format(java.util.Locale.US, b / 1e3)
}
