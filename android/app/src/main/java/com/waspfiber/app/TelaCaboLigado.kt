package com.waspfiber.app

import androidx.compose.material3.OutlinedCard
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import org.json.JSONObject

/** um cabo sendo ligado (ou com a rota sendo refeita) */
data class RotaPendente(val cabo: String, val destino: ItemDiagrama, val conteudoDestino: JSONObject,
                        val versaoDestino: String, val caboDestino: String?,
                        val inicial: List<Pair<Double, Double>>)

fun coordenadaDoLocal(conteudo: JSONObject): Pair<Double, Double>? {
    val l = conteudo.optJSONObject("local") ?: return null
    if (!l.has("lat") || l.isNull("lat") || !l.has("lon") || l.isNull("lon")) return null
    val la = l.optDouble("lat"); val lo = l.optDouble("lon")
    return if (la.isNaN() || lo.isNaN()) null else la to lo
}

fun itemMinimo(did: String, titulo: String) =
    ItemDiagrama(did, titulo, "", "", null, null, 0, 0, "", 0.0, "")

/** Cartao no topo das fibras do cabo: pra onde ele vai, ou o botao de ligar. */
@Composable
fun CartaoEnlace(enlace: JSONObject?, aoLigar: () -> Unit, aoAbrir: () -> Unit,
                 aoRota: () -> Unit, aoDesligar: () -> Unit) {
    OutlinedCard(Modifier.fillMaxWidth().padding(12.dp),
         colors = CardDefaults.outlinedCardColors(containerColor = MaterialTheme.colorScheme.surface,
                                          contentColor = MaterialTheme.colorScheme.onSurface)) {
        Column(Modifier.padding(14.dp)) {
            if (enlace == null) {
                Text("Este cabo fica só neste local.", fontSize = 14.sp)
                Text("Ligue-o ao cabo do outro local para o mapa mostrar a rota e o sinal seguir.",
                     fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                Spacer(Modifier.padding(4.dp))
                Button(shape = MaterialTheme.shapes.extraSmall, onClick = aoLigar, modifier = Modifier.fillMaxWidth()) { Text("Ligar a outro local") }
            } else {
                val metros = enlace.optDouble("metros", 0.0).let { if (it.isNaN()) 0.0 else it }
                Text("Continua em ${enlace.optString("titulo").ifEmpty { enlace.optString("diagrama") }}", fontSize = 15.sp)
                Text("${formatarMetros(metros)}  •  sai pela ponta ${enlace.optString("saida", "B")}  •  " +
                     "perda %.2f dB".format(java.util.Locale.US, Enlaces.perda(metros)).replace(".", ","),
                     fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                Spacer(Modifier.padding(4.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Button(shape = MaterialTheme.shapes.extraSmall, onClick = aoAbrir, modifier = Modifier.weight(1f)) { Text("Abrir lá") }
                    OutlinedButton(shape = MaterialTheme.shapes.extraSmall, onClick = aoRota, modifier = Modifier.weight(1f)) { Text("Rota") }
                    OutlinedButton(shape = MaterialTheme.shapes.extraSmall, onClick = aoDesligar, modifier = Modifier.weight(1f)) { Text("Desligar") }
                }
            }
        }
    }
}

/** passo 1: para qual local o cabo vai */
@Composable
fun DialogoEscolherLocal(locais: List<ItemDiagrama>?, atual: String, aoEscolher: (ItemDiagrama) -> Unit,
                         aoFechar: () -> Unit) {
    AlertDialog(onDismissRequest = aoFechar,
        title = { Text("O cabo vai para qual local?") },
        text = {
            if (locais == null) CircularProgressIndicator()
            else {
                val outros = locais.filter { it.id != atual }
                if (outros.isEmpty()) Text("Não há outro local nesta cidade.")
                LazyColumn(Modifier.heightIn(max = 380.dp)) {
                    items(outros, key = { it.id }) { it2 ->
                        TextButton(onClick = { aoEscolher(it2) }, modifier = Modifier.fillMaxWidth()) {
                            IconeTipo(it2.tipo)
                            Spacer(Modifier.width(10.dp))
                            Text(it2.titulo, modifier = Modifier.weight(1f), color = MaterialTheme.colorScheme.onSurface)
                            if (it2.lat == null) Text("sem local", fontSize = 11.sp, color = MaterialTheme.colorScheme.tertiary)
                        }
                    }
                }
            }
        },
        confirmButton = { Button(shape = MaterialTheme.shapes.extraSmall, onClick = aoFechar) { Text("Cancelar") } })
}

/** passo 2: qual cabo do outro local e este mesmo (ou criar la) */
@Composable
fun DialogoEscolherCaboDestino(destino: ItemDiagrama, conteudo: JSONObject, fibras: Int,
                               aoEscolher: (String?) -> Unit, aoFechar: () -> Unit) {
    val m = Modelo(JSONObject(conteudo.toString()))
    val candidatos = m.equipamentos().filter {
        it.tipo == Modelo.CABO && (it.modulos.firstOrNull()?.portas?.size ?: 0) == fibras &&
            Enlaces.enlace(conteudo, it.id) == null
    }
    AlertDialog(onDismissRequest = aoFechar,
        title = { Text("Cabo em ${destino.titulo}") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Text("É o mesmo cabo de $fibras fibras. Já existe lá?", fontSize = 13.sp,
                     color = MaterialTheme.colorScheme.onSurfaceVariant)
                for (c in candidatos) TextButton(onClick = { aoEscolher(c.id) }, modifier = Modifier.fillMaxWidth()) {
                    Text(c.nome, color = MaterialTheme.colorScheme.onSurface, modifier = Modifier.weight(1f))
                }
                Button(shape = MaterialTheme.shapes.extraSmall, onClick = { aoEscolher(null) }, modifier = Modifier.fillMaxWidth()) {
                    Text(if (candidatos.isEmpty()) "Criar o cabo lá" else "Não, criar o cabo lá")
                }
            }
        },
        confirmButton = { Button(shape = MaterialTheme.shapes.extraSmall, onClick = aoFechar) { Text("Cancelar") } })
}
