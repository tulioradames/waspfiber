package com.waspfiber.app

import android.content.Context
import android.content.Intent
import android.net.Uri
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Checkbox
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.FileProvider
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONArray
import java.io.File

/** M0.38: importar KML/KMZ (pontos -> itens do mapa, linhas -> traçados) e
 *  exportar a cidade em KMZ (compartilhar: Google Earth, WhatsApp, e-mail). */
object ImportarKml {
    /** "AUTO" = pelo nome de cada ponto; "" = não importar */
    val opcoes: List<Pair<String, String>> = ArrayList<Pair<String, String>>().apply {
        add(Pair("AUTO", "Pelo nome (POP, CEO, CTO...)"))
        for (t in Tipos.todos) add(Pair(t, Tipos.rotulo(t)))
        add(Pair("", "Não importar"))
    }

    fun rotulo(v: String) = opcoes.firstOrNull { it.first == v }?.second ?: v

    suspend fun lerArquivo(ctx: Context, uri: Uri): Pair<String, Kml.Lido> = withContext(Dispatchers.IO) {
        val nome = ctx.contentResolver.query(uri, arrayOf(android.provider.OpenableColumns.DISPLAY_NAME), null, null, null)
            ?.use { c -> if (c.moveToFirst()) c.getString(0) else null } ?: "arquivo.kmz"
        val bytes = ctx.contentResolver.openInputStream(uri)?.use { ent ->
            val saida = java.io.ByteArrayOutputStream()
            val buf = ByteArray(65536)
            while (true) {
                val n = ent.read(buf)
                if (n < 0) break
                saida.write(buf, 0, n)
                if (saida.size() > Kml.MAX_KML) throw Kml.ErroKml("Arquivo grande demais.")
            }
            saida.toByteArray()
        } ?: throw Kml.ErroKml("Não consegui abrir o arquivo.")
        nome to Kml.ler(bytes)
    }

    data class Resultado(val criados: Int, val tracados: Int, val pulados: Int, val falhas: List<String>,
                         val parou: String)

    /** cria os itens (um por ponto; sem internet ficam na fila) e manda os traçados */
    suspend fun importar(cidade: Cidade, lido: Kml.Lido, escolhas: Map<String, String>, comTracados: Boolean,
                         pular: Boolean, usados0: Set<String>, tracadosAtuais: List<Tracado>,
                         postesAtuais: List<Kml.PosteConhecido> = emptyList(),
                         cancelado: () -> Boolean, progresso: (Int, Int, String) -> Unit): Resultado {
        val usados = usados0.map { it.trim().lowercase() }.toMutableSet()
        val fila = mutableListOf<Triple<String, String, Kml.Ponto>>()
        var pulados = 0
        for (g in Kml.grupos(lido.pontos)) {
            val tg = escolhas[g.pasta].orEmpty()
            if (tg.isEmpty()) continue
            for (p in g.pontos) {
                val tipo = if (tg == "AUTO") p.tipo.ifEmpty { "CTO" } else tg
                var nome = p.nome.trim().take(80)
                if (nome.isNotEmpty() && pular && nome.lowercase() in usados) { pulados++; continue }
                if (nome.isEmpty()) {
                    val base = Tipos.prefixoNome(tipo); var i = 1
                    while ("%s %02d".format(base, i).lowercase() in usados) i++
                    nome = "%s %02d".format(base, i)
                }
                usados += nome.lowercase()
                fila += Triple(tipo, nome, p)
            }
        }
        // M1.5: postes primeiro, pra CEO / CTO / Reserva do arquivo ja nascerem presos neles
        fila.sortBy { it.first != "POSTE" }
        val postes = postesAtuais.toMutableList()
        var tracados = if (comTracados) lido.linhas else emptyList()
        if (pular) {
            fun chave(nome: String, pts: List<Pair<Double, Double>>): String {
                val a = pts[0]; val b = pts[pts.size - 1]
                return String.format(java.util.Locale.US, "%s|%d|%.6f,%.6f|%.6f,%.6f",
                                     nome, pts.size, a.first, a.second, b.first, b.second)
            }
            val ja = tracadosAtuais.map { chave(it.nome, it.pontos) }.toSet()
            val antes = tracados.size
            tracados = tracados.filter { chave(it.nome, it.pontos) !in ja }
            pulados += antes - tracados.size
        }
        val total = fila.size + if (tracados.isNotEmpty()) 1 else 0
        var criados = 0; val falhas = mutableListOf<String>(); var parou = ""
        for ((k, t) in fila.withIndex()) {
            val (tipo, nome, p) = t
            if (cancelado()) { parou = "Cancelado no meio: o que já foi criado ficou."; break }
            progresso(k, total, "${Tipos.rotulo(tipo)} · $nome")
            try {
                val poste = if (tipo in Tipos.noPoste) postes.firstOrNull { it.id == Kml.posteDoPonto(p, postes) } else null
                val criado = Repo.criarDiagrama(cidade.id, nome, Local.novoDiagrama(
                    tipo, nome, cidade.titulo, p.endereco, poste?.lat ?: p.lat, poste?.lon ?: p.lon,
                    p.desc.take(4000), poste?.id.orEmpty()))
                if (tipo == "POSTE") postes += Kml.PosteConhecido(criado.id, nome, p.lat, p.lon)
                criados++
            } catch (e: ErroServidor) {
                if (e.status == 401) { parou = e.message.orEmpty(); break }
                falhas += "$nome: ${e.message}"
            }
        }
        var nTr = 0
        if (tracados.isNotEmpty() && parou.isEmpty()) {
            progresso(fila.size, total, "Traçados (${tracados.size})")
            try {
                for (bloco in tracados.chunked(200))
                    nTr += Repo.adicionarTracados(cidade.id, JSONArray(bloco.map { Kml.tracadoJson(it) }))
            } catch (e: ErroServidor) {
                falhas += if (e.semConexao) "Traçados: precisam de internet (importe de novo com conexão)"
                          else "Traçados: ${e.message}"
            }
        }
        return Resultado(criados, nTr, pulados, falhas, parou)
    }

    /** gera o KMZ da cidade e abre o "compartilhar" do Android */
    fun compartilhar(ctx: Context, cidade: Cidade, itens: List<ItemDiagrama>, tracados: List<Tracado>): Int {
        val pasta = File(ctx.cacheDir, "exportar").apply { mkdirs(); listFiles()?.forEach { it.delete() } }
        val nome = cidade.titulo.replace(Regex("[\\\\/:*?\"<>|]+"), "-").trim().ifEmpty { "WaspFiber" }
        val arq = File(pasta, "$nome.kmz")
        val comLocal = itens.filter { it.lat != null && it.lon != null }
        arq.writeBytes(Kml.kmz(Kml.montarKml(cidade.titulo, comLocal, tracados)))
        val uri = FileProvider.getUriForFile(ctx, ctx.packageName + ".arquivos", arq)
        val envio = Intent(Intent.ACTION_SEND).setType("application/vnd.google-earth.kmz")
            .putExtra(Intent.EXTRA_STREAM, uri).putExtra(Intent.EXTRA_SUBJECT, "$nome (WaspFiber)")
            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        ctx.startActivity(Intent.createChooser(envio, "Enviar KMZ").addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        return comLocal.size
    }
}

@Composable
fun DialogoImportarKml(nomeArquivo: String, lido: Kml.Lido, usados: Set<String>, aoCancelar: () -> Unit,
                       aoImportar: (Map<String, String>, Boolean, Boolean) -> Unit) {
    val grupos = remember(lido) { Kml.grupos(lido.pontos) }
    val escolhas = remember(lido) {
        mutableStateMapOf<String, String>().apply { grupos.forEach { put(it.pasta, if (it.misturado) "AUTO" else it.sugerido) } }
    }
    var comTracados by remember { mutableStateOf(lido.linhas.isNotEmpty()) }
    var pular by remember { mutableStateOf(true) }
    val usadosMin = remember(usados) { usados.map { it.trim().lowercase() }.toSet() }
    AlertDialog(
        onDismissRequest = aoCancelar,
        title = { Text("Importar $nomeArquivo", maxLines = 2, overflow = TextOverflow.Ellipsis) },
        text = {
            Column {
                val fora: String = if (lido.poligonos > 0) " (" + quantos(lido.poligonos, "área") + " fora)" else ""
                Text(quantos(lido.pontos.size, "ponto") + " e " + quantos(lido.linhas.size, "linha") + fora,
                     fontSize = 14.sp)
                if (grupos.isNotEmpty()) {
                    Text("Cada pasta entra como:", fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant,
                         modifier = Modifier.padding(top = 10.dp, bottom = 4.dp))
                    LazyColumn(Modifier.heightIn(max = 260.dp)) {
                        items(grupos, key = { it.pasta }) { g ->
                            var aberto by remember { mutableStateOf(false) }
                            val ja = g.pontos.count { it.nome.trim().lowercase() in usadosMin }
                            Row(Modifier.fillMaxWidth().padding(vertical = 2.dp), verticalAlignment = Alignment.CenterVertically) {
                                Column(Modifier.weight(1f)) {
                                    Text(g.pasta.ifEmpty { "(sem pasta)" }, fontSize = 14.sp, maxLines = 2,
                                         overflow = TextOverflow.Ellipsis)
                                    val sufixo: String = if (ja == 0) "" else if (ja == 1) " · 1 já existe" else " · $ja já existem"
                                    Text(quantos(g.pontos.size, "ponto") + sufixo,
                                         fontSize = 11.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                                }
                                Box {
                                    TextButton(onClick = { aberto = true }) {
                                        Text(ImportarKml.rotulo(escolhas[g.pasta].orEmpty()).substringBefore(" ("), fontSize = 13.sp)
                                    }
                                    DropdownMenu(expanded = aberto, onDismissRequest = { aberto = false }) {
                                        for ((v, r) in ImportarKml.opcoes) DropdownMenuItem(
                                            text = { Text(r) }, onClick = { escolhas[g.pasta] = v; aberto = false })
                                    }
                                }
                            }
                            HorizontalDivider()
                        }
                    }
                }
                if (lido.linhas.isNotEmpty()) Row(verticalAlignment = Alignment.CenterVertically) {
                    Checkbox(comTracados, { comTracados = it })
                    Text("${quantos(lido.linhas.size, "linha")} como traçados", fontSize = 13.sp)
                }
                if (grupos.isNotEmpty()) Row(verticalAlignment = Alignment.CenterVertically) {
                    Checkbox(pular, { pular = it })
                    Text("Pular nomes que já existem", fontSize = 13.sp)
                }
                Text("A descrição de cada ponto vira a observação.", fontSize = 11.sp,
                     color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        },
        confirmButton = {
            TextButton(onClick = { aoImportar(escolhas.toMap(), comTracados, pular) },
                       enabled = escolhas.values.any { it.isNotEmpty() } || comTracados) { Text("Importar") }
        },
        dismissButton = { TextButton(onClick = aoCancelar) { Text("Cancelar") } },
    )
}

@Composable
fun DialogoProgresso(texto: String, feitos: Int, total: Int, aoCancelar: () -> Unit) {
    AlertDialog(
        onDismissRequest = {},
        title = { Text("Importando") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text("${minOf(feitos + 1, total)} de $total · $texto", maxLines = 2, overflow = TextOverflow.Ellipsis)
                LinearProgressIndicator(progress = { if (total == 0) 0f else feitos.toFloat() / total },
                                        modifier = Modifier.fillMaxWidth())
            }
        },
        confirmButton = { TextButton(onClick = aoCancelar) { Text("Cancelar") } },
    )
}
