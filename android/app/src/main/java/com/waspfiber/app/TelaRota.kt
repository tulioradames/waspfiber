package com.waspfiber.app

import androidx.compose.material3.OutlinedCard
import android.graphics.Bitmap
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import org.osmdroid.util.GeoPoint

val COR_CABO = 0xFF4DD0E1.toInt()

/** M0.39: ponto do trecho mais perto do toque, em pixels: indice i do trecho
 *  pontos[i]-pontos[i+1], ou -1 se nenhum estiver a menos de `raio` pixels. */
internal fun trechoPerto(mapa: MapaCampo, pontos: List<Pair<Double, Double>>, toque: GeoPoint, raio: Float): Int {
    val proj = mapa.projecao()
    val t = proj(toque)
    var melhor = -1
    var dist: Double = (raio * raio).toDouble()
    for (i in 0 until pontos.size - 1) {
        val a = proj(GeoPoint(pontos[i].first, pontos[i].second))
        val b = proj(GeoPoint(pontos[i + 1].first, pontos[i + 1].second))
        val dx: Double = (b.x - a.x).toDouble()
        val dy: Double = (b.y - a.y).toDouble()
        val comp: Double = dx * dx + dy * dy
        var f: Double = if (comp == 0.0) 0.0 else ((t.x - a.x) * dx + (t.y - a.y) * dy) / comp
        f = f.coerceIn(0.0, 1.0)
        val ex: Double = a.x + f * dx - t.x
        val ey: Double = a.y + f * dy - t.y
        val d: Double = ex * ex + ey * ey
        if (d <= dist) { melhor = i; dist = d }
    }
    return melhor
}

/** Tracar por onde o cabo passa: comeca no local de origem, cada toque no
 *  mapa e um poste/esquina, e termina no local de destino. Calcula a metragem.
 *  M0.39: tambem altera um tracado pronto - segurar e arrastar um ponto move,
 *  tocar na linha poe um ponto no meio, tocar num ponto deixa tira-lo.
 *  Sem origem/destino (tracado do KML) todos os pontos se mexem. */
@Composable
fun TelaRota(origem: Pair<Double, Double>?, tipoOrigem: String, nomeOrigem: String,
             destino: Pair<Double, Double>?, tipoDestino: String, nomeDestino: String,
             inicial: List<Pair<Double, Double>>,
             aoConcluir: (List<Pair<Double, Double>>, Double) -> Unit, aoCancelar: () -> Unit,
             titulo: String = "", cor: Int = COR_CABO, outros: List<ItemDiagrama> = emptyList()) {
    val ctx = LocalContext.current
    val densidade: Float = ctx.resources.displayMetrics.density
    val fixo: Boolean = origem != null && destino != null
    // com origem/destino, so os pontos do meio; sem, todos
    val meio = remember {
        mutableStateListOf<Pair<Double, Double>>().apply {
            if (!fixo) addAll(inicial)
            else if (inicial.size > 2) addAll(inicial.subList(1, inicial.size - 1))
        }
    }
    val historico = remember { ArrayList<List<Pair<Double, Double>>>() }
    var rev by remember { mutableIntStateOf(0) }
    var escolhido by remember { mutableIntStateOf(-1) }      // indice em meio
    val editando: Boolean = remember { meio.isNotEmpty() }

    fun todos(): List<Pair<Double, Double>> {
        val r = ArrayList<Pair<Double, Double>>()
        if (origem != null && destino != null) { r.add(origem); r.addAll(meio); r.add(destino) }
        else r.addAll(meio)
        return r
    }
    fun guardar() {
        historico.add(ArrayList(meio))
        if (historico.size > 200) historico.removeAt(0)
    }
    fun desfazer() {
        if (historico.isEmpty()) return
        val volta: List<Pair<Double, Double>> = historico.removeAt(historico.lastIndex)
        meio.clear(); meio.addAll(volta)
        escolhido = -1; rev++
    }
    /** toque no mapa: perto da linha poe um ponto no meio; longe, continua a linha */
    val mapa = remember { MapaCampo() }
    fun tocar(p: GeoPoint) {
        val pts = todos()
        val i: Int = trechoPerto(mapa, pts, p, 22f * densidade)
        guardar()
        val novo: Pair<Double, Double> = p.latitude to p.longitude
        if (i >= 0) {
            val j: Int = if (fixo) i else i + 1
            meio.add(j.coerceIn(0, meio.size), novo)
        } else meio.add(novo)
        escolhido = -1; rev++
    }

    val fonte = remember { Preferencias.fonteMapa(ctx) }
    BackHandler {
        when {
            escolhido >= 0 -> escolhido = -1
            historico.isNotEmpty() -> desfazer()
            else -> aoCancelar()
        }
    }

    val r0 = rev        // recompõe a barra quando mexe
    val agora = todos()
    val metros: Double = if (agora.size >= 2) Enlaces.distancia(agora) else 0.0

    val normal = remember { Tipos.ponto(ctx) }
    val grande = remember { Bitmap.createScaledBitmap(normal, normal.width * 2, normal.height * 2, true) }
    LaunchedEffect(rev, escolhido, outros, Tema.sol) {
        val pinos = mutableListOf<PinoMapa>()
        for (item in outros) {
            val p = GeoPoint(item.lat ?: continue, item.lon ?: continue)
            pinos += PinoMapa("local:" + item.id, p, Tipos.marcador(ctx, item.tipo, false), item.titulo) {
                tocar(p)
            }
        }
        // O toque na linha passa pelo mapa para sabermos a coordenada exata da inserção.
        mapa.linhas = listOf(LinhaMapa(todos().map { GeoPoint(it.first, it.second) }, cor, 9f))
        if (origem != null && destino != null) {
            pinos += PinoMapa("origem", GeoPoint(origem.first, origem.second),
                Tipos.marcador(ctx, tipoOrigem, false), nomeOrigem, 2)
            pinos += PinoMapa("destino", GeoPoint(destino.first, destino.second),
                Tipos.marcador(ctx, tipoDestino, false), nomeDestino, 2)
        }
        for (idx in meio.indices) {
            val arraste = ArrasteMapa(
                iniciar = { guardar() },
                mover = { p ->
                    val k = if (fixo) idx + 1 else idx
                    mapa.moverLinha(todos().mapIndexed { j, ponto ->
                        if (j == k) p else GeoPoint(ponto.first, ponto.second)
                    })
                },
                terminar = { p ->
                    meio[idx] = p.latitude to p.longitude
                    escolhido = -1; rev++
                }
            )
            pinos += PinoMapa("ponto:" + idx, GeoPoint(meio[idx].first, meio[idx].second),
                if (idx == escolhido) grande else normal, "Ponto ${idx + 1}", 3, aoArrastar = arraste) {
                escolhido = if (escolhido == idx) -1 else idx
            }
        }
        mapa.pinos = pinos
    }
    LaunchedEffect(Unit) {
        mapa.enquadrar(todos().map { GeoPoint(it.first, it.second) }, zoom = 18.0, margem = 0.17f)
    }

    Column(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background)
        .statusBarsPadding().navigationBarsPadding()) {
        OutlinedCard(Modifier.padding(10.dp).fillMaxWidth(),
             colors = CardDefaults.outlinedCardColors(containerColor = MaterialTheme.colorScheme.surface)) {
            Column(Modifier.padding(12.dp)) {
                Text(titulo.ifEmpty { "$nomeOrigem  →  $nomeDestino" }, fontSize = 15.sp)
                val dica: String = if (editando || !fixo)
                    "Segure e arraste um ponto para mover. Toque na linha para pôr um ponto no meio, " +
                    "fora dela para continuar. Toque num ponto para tirar."
                else "Toque nos postes / esquinas por onde o cabo passa, na ordem."
                Text(dica, fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
        MostrarMapa(mapa, fonte, Modifier.fillMaxWidth().weight(1f)) { p ->
            if (escolhido >= 0) escolhido = -1 else tocar(p)
        }
        OutlinedCard(Modifier.padding(10.dp).fillMaxWidth(),
             colors = CardDefaults.outlinedCardColors(containerColor = MaterialTheme.colorScheme.surface)) {
            Column(Modifier.padding(14.dp)) {
                val qtd: Int = if (fixo) meio.size else agora.size
                Text(formatarMetros(metros) + "  ·  ${quantos(qtd, "ponto")}", style = MaterialTheme.typography.titleLarge)
                if (fixo) Text("Perda do cabo: %.2f dB".format(java.util.Locale.US, Enlaces.perda(metros)).replace(".", ","),
                               fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                if (escolhido in meio.indices) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text("Ponto ${escolhido + 1}", fontSize = 14.sp, modifier = Modifier.weight(1f))
                        TextButton(onClick = {
                            guardar(); meio.removeAt(escolhido); escolhido = -1; rev++
                        }) { Text("Tirar ponto") }
                    }
                }
                Spacer(Modifier.height(10.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedButton(shape = MaterialTheme.shapes.extraSmall, onClick = { desfazer() }, enabled = r0 >= 0 && historico.isNotEmpty(),
                                   modifier = Modifier.weight(1f)) { Text("Desfazer") }
                    OutlinedButton(shape = MaterialTheme.shapes.extraSmall, onClick = aoCancelar, modifier = Modifier.weight(1f)) { Text("Cancelar") }
                    Button(shape = MaterialTheme.shapes.extraSmall, onClick = { val t = todos(); aoConcluir(t, Enlaces.distancia(t)) },
                           enabled = agora.size >= 2, modifier = Modifier.weight(1f)) { Text("Concluir") }
                }
            }
        }
    }
}

fun formatarMetros(m: Double) =
    if (m >= 1000) "%.2f km".format(java.util.Locale.US, m / 1000).replace(".", ",") else "%.0f m".format(java.util.Locale.US, m)
