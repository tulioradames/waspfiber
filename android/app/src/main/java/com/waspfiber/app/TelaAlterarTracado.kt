package com.waspfiber.app

import android.widget.Toast
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.launch
import org.json.JSONObject

/** M0.39: tocou no tracado (linha do KML) no mapa da cidade -> "Alterar traçado". */
@Composable
fun TelaAlterarTracado(cidade: Cidade, tracado: Tracado, aoVoltar: () -> Unit, tratar: (ErroServidor) -> String) {
    val ctx = LocalContext.current
    val escopo = rememberCoroutineScope()
    var itens by remember { mutableStateOf<List<ItemDiagrama>>(emptyList()) }
    var salvando by remember { mutableStateOf(false) }
    LaunchedEffect(Unit) {
        itens = try { Repo.diagramas(cidade.id) } catch (e: ErroServidor) { emptyList() }
    }
    val cor: Int = try { android.graphics.Color.parseColor(tracado.cor.ifEmpty { Kml.COR_TRACADO }) }
                   catch (e: IllegalArgumentException) { 0xFFE2702A.toInt() }
    Box(Modifier.fillMaxSize()) {
        TelaRota(null, "", "", null, "", "", tracado.pontos,
                 aoConcluir = { pontos, _ ->
                     if (pontos == tracado.pontos) aoVoltar()
                     else if (!salvando) {
                         salvando = true
                         escopo.launch {
                             try {
                                 Repo.alterarTracado(cidade.id, tracado.id, pontos)
                                 Toast.makeText(ctx, "Traçado alterado (${formatarMetros(Enlaces.distancia(pontos))})",
                                                Toast.LENGTH_LONG).show()
                                 aoVoltar()
                             } catch (e: ErroServidor) {
                                 val msg: String = if (e.semConexao) "Sem internet: alterar o traçado precisa de conexão."
                                                   else tratar(e)
                                 Toast.makeText(ctx, msg, Toast.LENGTH_LONG).show()
                             } finally { salvando = false }
                         }
                     }
                 },
                 aoCancelar = aoVoltar, titulo = tracado.nome, cor = cor, outros = itens)
        if (salvando) SalvandoTracado()
    }
}

/** M0.39: tocou no cabo entre locais no mapa da cidade -> "Alterar traçado".
 *  Grava a rota (e a metragem) nos dois diagramas, como ao ligar o cabo. */
@Composable
fun TelaAlterarRotaCabo(cidade: Cidade, item: ItemDiagrama, cabo: CaboLigado, aoVoltar: () -> Unit,
                        tratar: (ErroServidor) -> String) {
    val ctx = LocalContext.current
    val escopo = rememberCoroutineScope()
    var docs by remember { mutableStateOf<Pair<Diagrama, Diagrama>?>(null) }
    var itens by remember { mutableStateOf<List<ItemDiagrama>>(emptyList()) }
    var erro by remember { mutableStateOf("") }
    var salvando by remember { mutableStateOf(false) }
    val caboLa: String = cabo.enlace.optString("cabo")
    LaunchedEffect(Unit) {
        try {
            val a = Repo.abrir(cidade.id, item.id)
            val b = Repo.abrir(cidade.id, cabo.destino)
            val la: JSONObject? = a.conteudo.optJSONObject("local")
            val lb: JSONObject? = b.conteudo.optJSONObject("local")
            erro = when {
                Enlaces.enlace(a.conteudo, cabo.id) == null || Enlaces.enlace(b.conteudo, caboLa) == null ->
                    "Este cabo não está mais ligado nos dois locais. Abra o diagrama e ligue o cabo de novo."
                la == null || lb == null || la.optDouble("lat").isNaN() || lb.optDouble("lat").isNaN() ->
                    "Os dois locais precisam estar marcados no mapa."
                else -> ""
            }
            if (erro.isEmpty()) docs = a to b
        } catch (e: ErroServidor) { erro = tratar(e) }
        itens = try { Repo.diagramas(cidade.id) } catch (e: ErroServidor) { emptyList() }
    }
    val par = docs
    if (par == null) {
        Box(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background), contentAlignment = Alignment.Center) {
            if (erro.isEmpty()) CircularProgressIndicator()
            else Column(Modifier.padding(24.dp), horizontalAlignment = Alignment.CenterHorizontally,
                        verticalArrangement = Arrangement.spacedBy(16.dp)) {
                Text(erro, textAlign = TextAlign.Center)
                Button(shape = MaterialTheme.shapes.extraSmall, onClick = aoVoltar) { Text("Voltar") }
            }
        }
        return
    }
    val a: Diagrama = par.first
    val b: Diagrama = par.second
    val la: JSONObject = a.conteudo.optJSONObject("local") ?: JSONObject()
    val lb: JSONObject = b.conteudo.optJSONObject("local") ?: JSONObject()
    val origem: Pair<Double, Double> = la.optDouble("lat") to la.optDouble("lon")
    val destino: Pair<Double, Double> = lb.optDouble("lat") to lb.optDouble("lon")
    val nomeA: String = la.optString("nome").ifEmpty { item.titulo }
    val nomeB: String = lb.optString("nome").ifEmpty { cabo.enlace.optString("titulo") }
    val inicial: List<Pair<Double, Double>> = remember {
        val r = Enlaces.rota(Enlaces.enlace(a.conteudo, cabo.id) ?: JSONObject())
        // a rota deste lado comeca aqui; se veio ao contrario (dado antigo), desvira
        if (r.size >= 2 && Enlaces.distancia(listOf(r.first(), origem)) > Enlaces.distancia(listOf(r.last(), origem)))
            r.reversed() else r
    }
    Box(Modifier.fillMaxSize()) {
        TelaRota(origem, la.optString("tipo"), nomeA, destino, lb.optString("tipo"), nomeB, inicial,
                 aoConcluir = { pontos, metros ->
                     if (!salvando) {
                         salvando = true
                         escopo.launch {
                             try {
                                 Enlaces.enlace(b.conteudo, caboLa)?.put("rota", Enlaces.rotaJson(pontos.reversed()))
                                     ?.put("metros", metros)
                                 Repo.salvar(cidade.id, b.id, b.conteudo, b.versao)
                                 Enlaces.enlace(a.conteudo, cabo.id)?.put("rota", Enlaces.rotaJson(pontos))
                                     ?.put("metros", metros)
                                 Repo.salvar(cidade.id, a.id, a.conteudo, a.versao)
                                 Toast.makeText(ctx, "Traçado do cabo alterado (${formatarMetros(metros)})",
                                                Toast.LENGTH_LONG).show()
                                 aoVoltar()
                             } catch (e: ErroServidor) {
                                 val msg: String = if (e.status == 409) "Alguém salvou um dos locais agora. Abra de novo e repita."
                                                   else tratar(e)
                                 Toast.makeText(ctx, msg, Toast.LENGTH_LONG).show()
                             } finally { salvando = false }
                         }
                     }
                 },
                 aoCancelar = aoVoltar, titulo = "${cabo.nome}: $nomeA → $nomeB",
                 outros = itens.filter { it.id != a.id && it.id != b.id })
        if (salvando) SalvandoTracado()
    }
}

@Composable
private fun SalvandoTracado() {
    Box(Modifier.fillMaxSize().background(Color(0x66000000)), contentAlignment = Alignment.Center) {
        CircularProgressIndicator()
    }
}
