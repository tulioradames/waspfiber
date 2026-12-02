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
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import org.json.JSONObject
import org.osmdroid.mapsforge.MapsForgeTileProvider
import org.osmdroid.mapsforge.MapsForgeTileSource
import org.osmdroid.tileprovider.MapTileProviderBasic
import org.osmdroid.tileprovider.util.SimpleRegisterReceiver
import org.osmdroid.views.MapView
import java.io.File

/** um mapa que o servidor tem: `caminho` e de onde baixar (M0.10: o da cidade) */
data class MapaRemoto(val id: String, val titulo: String, val descricao: String, val bytes: Long, val versao: String,
                      val caminho: String = Api.caminhoMapa(id))

/** o mapa so da cidade (M0.10), quando o servidor ja recortou */
fun Cidade.mapaRemoto(): MapaRemoto? = if (mapaEstado == "pronto" && mapaId.isNotEmpty())
    MapaRemoto(mapaId, titulo, "", mapaBytes, mapaVersao, Api.caminhoMapaCidade(id)) else null

/**
 * Mapa de ruas sem internet: o app baixa do servidor WaspFiber arquivos
 * Mapsforge (dados do OpenStreetMap, (c) colaboradores do OpenStreetMap,
 * licenca ODbL) e o proprio celular desenha as ruas, sem internet.
 * M0.10: um arquivo pequeno por cidade (o servidor recorta quando a cidade e
 * cadastrada) e o celular do tecnico da cidade baixa sozinho. Todos os
 * arquivos baixados sao desenhados juntos. O satelite continua vindo da internet.
 */
object MapaOffline {
    var instalados by mutableStateOf<Map<String, String>>(emptyMap())   // id -> versao
        private set
    var baixando by mutableStateOf<String?>(null)
    var progresso by mutableFloatStateOf(0f)
    var erro by mutableStateOf("")
    private var tarefa: Job? = null
    private var pasta: File? = null
    private val umPorVez = Mutex()

    private fun dir(ctx: Context) = (pasta ?: File(ctx.filesDir, "mapas").also { it.mkdirs(); pasta = it })
    private fun meta(ctx: Context) = File(dir(ctx), "instalados.json")

    /** le o que ja esta no celular (chamar ao abrir o app) */
    fun carregar(ctx: Context) {
        val j = try { JSONObject(meta(ctx).readText()) } catch (e: Exception) { JSONObject() }
        instalados = j.keys().asSequence().filter { File(dir(ctx), "$it.map").exists() }.associateWith { j.optString(it) }
    }

    private fun arquivos(ctx: Context) = instalados.keys.map { File(dir(ctx), "$it.map") }.filter { it.exists() }

    fun noWifi(ctx: Context): Boolean {
        val cm = ctx.getSystemService(Context.CONNECTIVITY_SERVICE) as ConnectivityManager
        val cap = cm.getNetworkCapabilities(cm.activeNetwork) ?: return false
        return cap.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) || cap.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET)
    }

    /** pela tela (botao Baixar): roda no fundo e mostra o progresso */
    fun baixar(ctx: Context, m: MapaRemoto) {
        if (baixando != null) return
        val app = ctx.applicationContext
        tarefa = Repo.escopo.launch {
            try { baixarAgora(app, m) } catch (e: ErroServidor) {
                withContext(Dispatchers.Main) {
                    erro = if (e.semConexao) "A conexao caiu. Toque em Baixar de novo: continua de onde parou." else (e.message ?: "Erro")
                }
            } catch (e: kotlinx.coroutines.CancellationException) {
                throw e
            } catch (e: Exception) {
                withContext(Dispatchers.Main) { erro = "Nao foi possivel gravar o mapa (espaco no celular?)." }
            }
        }
    }

    /** baixa ja (o verificador do fundo usa direto); continua de onde parou */
    suspend fun baixarAgora(ctx: Context, m: MapaRemoto) = umPorVez.withLock {
        if (instalados[m.id] == m.versao && File(dir(ctx), "${m.id}.map").exists()) return@withLock
        withContext(Dispatchers.Main) { baixando = m.id; erro = ""; progresso = 0f }
        try {
            val parte = File(dir(ctx), "${m.id}.map.parte")
            val marca = File(dir(ctx), "${m.id}.map.parte.versao")
            // parte de outra versao do mapa nao serve
            if (marca.exists() && marca.readText() != m.versao) parte.delete()
            marca.writeText(m.versao)
            Api.baixarMapa(m.caminho, parte) { feito, total ->
                val p = if (total > 0) feito.toFloat() / total else 0f
                Repo.escopo.launch(Dispatchers.Main) { progresso = p }
            }
            val alvo = File(dir(ctx), "${m.id}.map")
            withContext(Dispatchers.Main) {
                alvo.delete(); parte.renameTo(alvo); marca.delete()
                val j = try { JSONObject(meta(ctx).readText()) } catch (e: Exception) { JSONObject() }
                meta(ctx).writeText(j.put(m.id, m.versao).toString())
                carregar(ctx)
            }
        } finally {
            withContext(Dispatchers.Main + kotlinx.coroutines.NonCancellable) { baixando = null }
        }
    }

    fun cancelar() { tarefa?.cancel() }

    fun apagar(ctx: Context, id: String) {
        File(dir(ctx), "$id.map").delete()
        File(dir(ctx), "$id.map.parte").delete()
        val j = try { JSONObject(meta(ctx).readText()) } catch (e: Exception) { JSONObject() }
        j.remove(id); meta(ctx).writeText(j.toString())
        carregar(ctx)
    }

    fun bytesNoCelular(ctx: Context, id: String) = File(dir(ctx), "$id.map").takeIf { it.exists() }?.length() ?: 0L
    fun bytesParte(ctx: Context, id: String) = File(dir(ctx), "$id.map.parte").takeIf { it.exists() }?.length() ?: 0L

    /** poe no MapView o mapa escolhido: "mapa" = ruas do celular (se baixado), "satelite" = internet */
    fun aplicar(mapa: MapView, ctx: Context, fonte: String) {
        val fs = arquivos(ctx)
        // tira a camada offline anterior (a tela reaplica ao trocar mapa/satelite)
        mapa.overlays.filterIsInstance<CamadaOffline>().forEach { it.onDetach(mapa); mapa.overlays.remove(it) }
        // embaixo: o mapa da internet (fora das cidades baixadas continua aparecendo com sinal)
        mapa.setTileProvider(MapTileProviderBasic(ctx, fonteDeTiles(fonte)))
        if (fonte != "satelite" && fs.isNotEmpty()) {
            val origem = MapsForgeTileSource.createFromFiles(fs.toTypedArray(), null, "offline")
            // o tema padrao desenha texto e icones grandes demais nas telas de celular
            origem.setUserScaleFactor(0.62f)
            // em cima: as ruas desenhadas pelo celular (sem internet) onde ha mapa baixado
            mapa.overlays.add(0, CamadaOffline(MapsForgeTileProvider(SimpleRegisterReceiver(ctx), origem, null), ctx))
            mapa.maxZoomLevel = 21.0
        } else {
            mapa.maxZoomLevel = if (fonte == "satelite") 18.0 else 19.0
        }
        if (mapa.zoomLevelDouble > mapa.maxZoomLevel) mapa.controller.setZoom(mapa.maxZoomLevel)
        mapa.invalidate()
    }
}

/** as ruas do celular por cima do mapa da internet; onde nao ha mapa baixado fica transparente */
class CamadaOffline(provedor: MapsForgeTileProvider, ctx: Context) :
    org.osmdroid.views.overlay.TilesOverlay(provedor, ctx) {
    init {
        loadingBackgroundColor = android.graphics.Color.TRANSPARENT
        loadingLineColor = android.graphics.Color.TRANSPARENT
        setColorFilter(null)
    }
}

fun formatarBytes(b: Long): String = when {
    b >= 1_000_000_000 -> "%.1f GB".format(java.util.Locale.US, b / 1e9).replace(".", ",")
    b >= 1_000_000 -> "%.1f MB".format(java.util.Locale.US, b / 1e6).replace(".", ",")
    else -> "%.0f KB".format(java.util.Locale.US, b / 1e3)
}
