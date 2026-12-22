package com.waspfiber.app

import androidx.compose.material3.OutlinedCard
import android.Manifest
import android.content.pm.PackageManager
import android.location.Location
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.ContextCompat
import kotlinx.coroutines.launch
import org.json.JSONObject
import org.osmdroid.util.GeoPoint

/** Criar (item == null) ou corrigir um POP / CEO / CTO / Reserva Tecnica / Falha:
 *  tipo, nome, endereco e a localizacao pelo GPS do celular. */
@OptIn(ExperimentalMaterial3Api::class, androidx.compose.foundation.layout.ExperimentalLayoutApi::class)
@Composable
fun TelaEquipamento(cidade: Cidade, item: ItemDiagrama?, ponto: GeoPoint?, aoVoltar: () -> Unit,
                    aoFusoes: (ItemDiagrama) -> Unit, tratar: (ErroServidor) -> String,
                    posteInicial: String = "") {
    val ctx = LocalContext.current
    val escopo = rememberCoroutineScope()
    var tipo by remember { mutableStateOf(item?.tipo?.ifEmpty { "CTO" } ?: "CTO") }
    // M1.5: CEO / CTO / Reserva Tecnica pode ficar presa num poste (localizacao = a do poste)
    var poste by remember { mutableStateOf(item?.poste ?: posteInicial) }
    var postes by remember { mutableStateOf<List<ItemDiagrama>>(emptyList()) }
    var postesCarregados by remember { mutableStateOf(false) }
    var nome by remember { mutableStateOf(item?.titulo ?: "") }
    // M0.18: local novo ja vem com nome sugerido ("CTO 04"), igual ao PC
    var titulosCidade by remember { mutableStateOf<List<String>>(emptyList()) }
    var sugestao by remember { mutableStateOf("") }
    fun sugerir() {
        if (item != null || (nome.isNotBlank() && nome != sugestao)) return
        val usados = titulosCidade.map { it.trim().lowercase() }.toSet()
        var i = 1
        val base = Tipos.prefixoNome(tipo)
        while ("%s %02d".format(base, i).lowercase() in usados) i++
        sugestao = "%s %02d".format(base, i); nome = sugestao
    }
    LaunchedEffect(Unit) {
        val daCidade = try { Postes.resolver(Repo.diagramas(cidade.id)).also { postesCarregados = true } }
                       catch (e: ErroServidor) { emptyList() }
        postes = daCidade.filter { it.tipo == "POSTE" && it.id != item?.id }
        if (item == null) {
            titulosCidade = daCidade.map { it.titulo }
            sugerir()
        }
    }
    val posteEscolhido = postes.firstOrNull { it.id == poste }?.takeIf { tipo in Tipos.noPoste }
    var endereco by remember { mutableStateOf(item?.endereco ?: "") }
    var obs by remember { mutableStateOf("") }        // M0.37: so ao criar (depois, pelo cartao do mapa)
    var lat by remember { mutableStateOf(item?.lat ?: ponto?.latitude) }
    var lon by remember { mutableStateOf(item?.lon ?: ponto?.longitude) }
    var origem by remember { mutableStateOf(if (item?.lat != null) "salva" else if (ponto != null) "mapa" else "") }
    var diagrama by remember { mutableStateOf<Diagrama?>(null) }
    var carregando by remember { mutableStateOf(item != null) }
    var salvando by remember { mutableStateOf(false) }
    var mensagem by remember { mutableStateOf("") }
    var conflito by remember { mutableStateOf("") }
    var gpsLigado by remember { mutableStateOf(false) }
    var ultimaLeitura by remember { mutableStateOf<Location?>(null) }
    var permitido by remember {
        mutableStateOf(ContextCompat.checkSelfPermission(ctx, Manifest.permission.ACCESS_FINE_LOCATION)
                       == PackageManager.PERMISSION_GRANTED)
    }
    val pedirPermissao = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestMultiplePermissions()) { r ->
        permitido = r.values.any { it }
        gpsLigado = permitido
    }
    // M1.5: equipamento novo pelo "Local aqui" (sem ponto): ja abre lendo o GPS e usa a
    // posicao de agora assim que chegar uma leitura boa (o GPS nao precisa de internet)
    var automatico by remember { mutableStateOf(item == null && ponto == null && posteInicial.isEmpty()) }
    LaunchedEffect(Unit) {
        if (automatico) {
            if (permitido) gpsLigado = true
            else pedirPermissao.launch(arrayOf(Manifest.permission.ACCESS_FINE_LOCATION,
                                               Manifest.permission.ACCESS_COARSE_LOCATION))
        }
    }

    // equipamento existente: busca o diagrama inteiro (o servidor precisa dele pra salvar)
    LaunchedEffect(item?.id) {
        if (item != null) {
            try { diagrama = Repo.abrir(cidade.id, item.id) } catch (e: ErroServidor) { mensagem = tratar(e) }
            carregando = false
        }
    }
    // GPS: so fica ligado enquanto a pessoa esta "usando minha posicao"
    DisposableEffect(gpsLigado, permitido) {
        val gps = if (gpsLigado && permitido) Gps(ctx) { leitura ->
            // M1.5: vale a leitura mais nova (onde a pessoa esta agora). So segura a anterior
            // por ate 3 s, e so se ela for bem mais precisa (ex.: a da rede piscando no meio do GPS)
            val atual = ultimaLeitura
            if (leitura.idadeMs() <= GPS_VALIDO_MS &&
                (atual == null || leitura.accuracy <= atual.accuracy + 5 ||
                 leitura.elapsedRealtimeNanos - atual.elapsedRealtimeNanos > 3_000_000_000L)) ultimaLeitura = leitura
        } else null
        if (gps != null && !gps.comecar()) mensagem = "Ligue a localização (GPS) do celular."
        onDispose { gps?.parar() }
    }

    fun usarLeitura() {
        ultimaLeitura?.let {
            lat = it.latitude; lon = it.longitude; origem = "gps"
            gpsLigado = false
            automatico = false
        }
    }
    LaunchedEffect(ultimaLeitura) {
        val l = ultimaLeitura
        if (automatico && gpsLigado && l != null && l.accuracy <= 25) usarLeitura()
    }

    fun salvar(forcar: Boolean = false) {
        if (nome.isBlank()) { mensagem = "Informe o nome."; return }
        salvando = true
        mensagem = ""
        escopo.launch {
            try {
                // M1.5: preso no poste - grava a coordenada do poste junto
                val p = posteEscolhido
                val la = p?.lat ?: lat; val lo = p?.lon ?: lon
                // lista de postes nao carregou: nao mexe no vinculo que ja existe
                val idPoste: String? = if (postesCarregados) p?.id.orEmpty() else null
                if (item == null) {
                    val conteudo = Local.novoDiagrama(tipo, nome.trim(), cidade.titulo, endereco.trim(), la, lo,
                                                      obs.trim(), idPoste ?: poste)
                    EstadoOffline.recemCriado = Repo.criarDiagrama(cidade.id, nome.trim(), conteudo).id
                } else {
                    val d = diagrama ?: Repo.abrir(cidade.id, item.id)
                    val conteudo = Local.atualizar(JSONObject(d.conteudo.toString()), tipo, nome.trim(),
                                                   endereco.trim(), la, lo, idPoste)
                    Repo.salvar(cidade.id, item.id, conteudo, d.versao, forcar)
                }
                aoVoltar()
            } catch (e: ErroServidor) {
                if (e.status == 409) conflito = e.extra?.optString("alterado_por").orEmpty().ifEmpty { "Outra pessoa" }
                else mensagem = tratar(e)
            } finally {
                salvando = false
            }
        }
    }

    // M1.5: excluir o local pelo celular (vai pra lixeira do servidor, igual ao PC)
    var perguntarExcluir by remember { mutableStateOf(false) }
    var excluindo by remember { mutableStateOf(false) }
    fun excluir() {
        val alvo = item ?: return
        excluindo = true
        mensagem = ""
        escopo.launch {
            try {
                excluirLocal(cidade, alvo)
                aoVoltar()
            } catch (e: ErroServidor) {
                mensagem = textoErroExcluir(e, tratar)
            } finally {
                excluindo = false
            }
        }
    }
    if (perguntarExcluir && item != null)
        PerguntaExcluir(item, aoConfirmar = { perguntarExcluir = false; excluir() },
                        aoCancelar = { perguntarExcluir = false })

    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        topBar = { Column {
            BarraTopoWeb(
                navigationIcon = { IconButton(onClick = aoVoltar) { Icon(IconesWasp.arrowLeft, "Voltar") } },
                title = { Text(if (item == null) "Novo local" else item.titulo, ) },
                actions = {
                    if (item != null) {
                        if (excluindo) CircularProgressIndicator(Modifier.size(22.dp), strokeWidth = 2.dp)
                        else IconButton(onClick = { perguntarExcluir = true }, enabled = !salvando) {
                            Icon(IconesWasp.trash2, "Excluir")
                        }
                    }
                },
                colors = TopAppBarDefaults.topAppBarColors(containerColor = MaterialTheme.colorScheme.surface),
            )
            FaixaOffline()
        } },
    ) { pad ->
        if (carregando) Box(Modifier.fillMaxSize().padding(pad)) {
            CircularProgressIndicator(Modifier.align(Alignment.Center))
        } else Column(
            Modifier.fillMaxSize().padding(pad).imePadding().verticalScroll(rememberScrollState())
                .padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Text("Tipo de local", style = MaterialTheme.typography.titleMedium)
            androidx.compose.foundation.layout.FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                for (t in Tipos.todos) {
                    // com poste escolhido (veio do poste), so os tipos que vao em poste
                    if (posteInicial.isNotEmpty() && item == null && t !in Tipos.noPoste) continue
                    FilterChip(selected = tipo == t, onClick = { tipo = t; sugerir() },
                               label = { Text(Tipos.rotulo(t)) }, leadingIcon = { IconeTipo(t, 18) })
                }
            }
            if (tipo == "POSTE")
                Text("Sem diagrama de fusão: depois coloque nele as CEOs, CTOs e Reservas Técnicas " +
                     "(elas ficam na localização do poste).",
                     color = MaterialTheme.colorScheme.onSurfaceVariant, fontSize = 12.sp)
            else if (tipo in Tipos.semDiagrama)
                Text("Sem diagrama de fusão: só a observação e as fotos.",
                     color = MaterialTheme.colorScheme.onSurfaceVariant, fontSize = 12.sp)
            if (tipo in Tipos.noPoste && postes.isNotEmpty()) {
                Text("No poste", style = MaterialTheme.typography.titleMedium)
                androidx.compose.foundation.layout.FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    FilterChip(selected = posteEscolhido == null, onClick = { poste = "" },
                               label = { Text("Nenhum") })
                    for (p in postes) FilterChip(selected = poste == p.id, onClick = { poste = p.id },
                                                 label = { Text(p.titulo) }, leadingIcon = { IconeTipo("POSTE", 18) })
                }
            }
            OutlinedTextField(nome, { nome = it }, label = { Text("Nome / identificação") },
                              placeholder = { Text("Ex.: CTO Prata 03") }, singleLine = true,
                              modifier = Modifier.fillMaxWidth())
            OutlinedTextField(endereco, { endereco = it }, label = { Text("Endereço") },
                              modifier = Modifier.fillMaxWidth())
            if (item == null)
                OutlinedTextField(obs, { obs = it }, label = { Text("Observação (opcional)") },
                                  placeholder = { Text("O que encontrou, acesso, o que falta fazer") },
                                  minLines = 2, maxLines = 6, modifier = Modifier.fillMaxWidth())

            posteEscolhido?.let { p ->
                OutlinedCard(colors = CardDefaults.outlinedCardColors(containerColor = MaterialTheme.colorScheme.surface,
                                                      contentColor = MaterialTheme.colorScheme.onSurface)) {
                    Column(Modifier.padding(16.dp)) {
                        Text("Localização", style = MaterialTheme.typography.titleMedium)
                        Spacer(Modifier.height(6.dp))
                        Text(if (p.lat != null && p.lon != null) "%.6f, %.6f".format(p.lat, p.lon) else "Poste sem localização",
                             fontSize = 18.sp)
                        Text("A do poste ${p.titulo} (mexa o poste para mudar)",
                             color = MaterialTheme.colorScheme.onSurfaceVariant, fontSize = 12.sp)
                    }
                }
            }
            if (posteEscolhido == null) OutlinedCard(colors = CardDefaults.outlinedCardColors(containerColor = MaterialTheme.colorScheme.surface,
                                                  contentColor = MaterialTheme.colorScheme.onSurface)) {
                Column(Modifier.padding(16.dp)) {
                    Text("Localização", style = MaterialTheme.typography.titleMedium)
                    Spacer(Modifier.height(6.dp))
                    Text(if (lat != null && lon != null) "%.6f, %.6f".format(lat, lon) else "Sem localização",
                         fontSize = 18.sp)
                    Text(when (origem) {
                        "gps" -> "Da sua posição (GPS)"
                        "mapa" -> "Ponto do mapa / sua posição ao tocar"
                        "salva" -> "A que já estava salva"
                        else -> "Use o GPS na frente da caixa"
                    }, color = MaterialTheme.colorScheme.onSurfaceVariant, fontSize = 12.sp)
                    Spacer(Modifier.height(12.dp))
                    if (gpsLigado) {
                        val l = ultimaLeitura
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp)
                            Spacer(Modifier.width(10.dp))
                            Text(if (l == null) "Procurando o GPS..."
                                 else "Precisao: ±%.0f m%s".format(l.accuracy,
                                     if (l.accuracy <= 10) " (boa)" else " (espere melhorar)"),
                                 color = if (l != null && l.accuracy <= 10) MaterialTheme.colorScheme.secondary
                                         else MaterialTheme.colorScheme.onSurface)
                        }
                        Spacer(Modifier.height(10.dp))
                        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                            Button(shape = MaterialTheme.shapes.extraSmall, onClick = { usarLeitura() }, enabled = ultimaLeitura != null,
                                   modifier = Modifier.weight(1f)) { Text("Usar esta posição") }
                            OutlinedButton(shape = MaterialTheme.shapes.extraSmall, onClick = { gpsLigado = false; automatico = false }) { Text("Cancelar") }
                        }
                    } else {
                        OutlinedButton(shape = MaterialTheme.shapes.extraSmall, onClick = {
                            ultimaLeitura = null
                            if (permitido) gpsLigado = true
                            else pedirPermissao.launch(arrayOf(Manifest.permission.ACCESS_FINE_LOCATION,
                                                               Manifest.permission.ACCESS_COARSE_LOCATION))
                        }, modifier = Modifier.fillMaxWidth()) {
                            Icon(IconesWasp.crosshair, null, Modifier.size(18.dp))
                            Spacer(Modifier.width(8.dp))
                            Text("Usar minha posição (GPS)")
                        }
                    }
                }
            }
            if (item != null && diagrama != null && tipo !in Tipos.semDiagrama) {
                val d = diagrama!!.conteudo
                Text("${quantos(d.optJSONArray("equipamentos")?.length() ?: 0, "equipamento")} e " +
                     "${quantos(d.optJSONArray("fusoes")?.length() ?: 0, "fusão", "fusões")} neste diagrama",
                     color = MaterialTheme.colorScheme.onSurfaceVariant, fontSize = 13.sp)
                OutlinedButton(shape = MaterialTheme.shapes.extraSmall, onClick = { aoFusoes(item) }, modifier = Modifier.fillMaxWidth()) {
                    Text("Abrir diagrama de fusão")
                }
            }
            if (mensagem.isNotEmpty()) Text(mensagem, color = MaterialTheme.colorScheme.error)
            Button(shape = MaterialTheme.shapes.extraSmall, onClick = { salvar() }, enabled = !salvando,
                   modifier = Modifier.fillMaxWidth().height(50.dp)) {
                if (salvando) CircularProgressIndicator(Modifier.size(22.dp), strokeWidth = 2.dp,
                                                        color = MaterialTheme.colorScheme.onPrimary)
                else Text(if (item == null) "Criar local" else "Salvar", fontSize = 16.sp)
            }
        }
    }

    if (conflito.isNotEmpty()) {
        AlertDialog(
            onDismissRequest = { conflito = "" },
            title = { Text("Outra pessoa salvou") },
            text = { Text("$conflito salvou este equipamento depois que você abriu. Salvar o seu por cima? " +
                          "(a versão anterior fica no histórico do servidor)") },
            confirmButton = { Button(shape = MaterialTheme.shapes.extraSmall, onClick = { conflito = ""; salvar(forcar = true) }) { Text("Salvar por cima") } },
            dismissButton = { TextButton(onClick = { conflito = "" }) { Text("Cancelar") } },
        )
    }
}

// ---------------- M1.5: excluir local (detalhes e cartao do mapa) ----------------
/** Exclui o local (vai pra lixeira do servidor; sem internet, fica na fila). Poste: solta os
 *  presos antes, deixando-os na coordenada do poste (igual ao PC). Devolve se ja chegou ao servidor. */
suspend fun excluirLocal(cidade: Cidade, alvo: ItemDiagrama): Boolean {
    val soltos = mutableListOf<String>()
    if (alvo.tipo == "POSTE") {
        for (preso in Repo.diagramas(cidade.id).filter { it.poste == alvo.id && it.id != alvo.id }) {
            soltos += preso.id
            val d = Repo.abrir(cidade.id, preso.id)
            val c = JSONObject(d.conteudo.toString())
            val loc = c.optJSONObject("local") ?: JSONObject()
            loc.put("poste", "")
            if (alvo.lat != null && alvo.lon != null) loc.put("lat", alvo.lat).put("lon", alvo.lon)
            c.put("local", loc)
            Repo.salvar(cidade.id, preso.id, c, d.versao)
        }
    }
    // M1.6: com a versao que este celular viu (409 se mudou depois) e os presos soltos
    val foi = Repo.excluirDiagrama(cidade.id, alvo.id, alvo.titulo, versaoBase = alvo.versao, soltos = soltos)
    EstadoOffline.rodada++
    return foi
}

fun textoErroExcluir(e: ErroServidor, tratar: (ErroServidor) -> String): String =
    if (e.status == 409) "Outra pessoa alterou este local (ou um equipamento preso nele) depois que você abriu. " +
        "Atualize e tente de novo."
    else tratar(e)

@Composable
fun PerguntaExcluir(item: ItemDiagrama, aoConfirmar: () -> Unit, aoCancelar: () -> Unit) {
    val presos = if (item.tipo == "POSTE") item.noPoste.size else 0
    AlertDialog(
        onDismissRequest = aoCancelar,
        title = { Text("Excluir ${Tipos.rotulo(item.tipo)}?") },
        text = {
            Text("\"${item.titulo}\" sai do mapa e vai para a lixeira do servidor " +
                 "(o administrador consegue recuperar)." +
                 (if (item.tipo !in Tipos.semDiagrama && (item.equipamentos > 0 || item.fusoes > 0))
                     "\n\nO diagrama de fusão vai junto: ${quantos(item.equipamentos, "equipamento")} e " +
                     "${quantos(item.fusoes, "fusão", "fusões")}." else "") +
                 (if (presos > 0) "\n\n${quantos(presos, "equipamento preso", "equipamentos presos")} " +
                     "nele fica${if (presos > 1) "m" else ""} no lugar do poste, sem o vínculo." else "") +
                 (if (EstadoOffline.semConexao) "\n\nSem internet: some do mapa agora e é excluído " +
                     "no servidor quando a internet voltar." else ""))
        },
        confirmButton = {
            Button(shape = MaterialTheme.shapes.extraSmall, colors = androidx.compose.material3.ButtonDefaults.buttonColors(containerColor = MaterialTheme.colorScheme.error), onClick = aoConfirmar) { Text("Excluir") }
        },
        dismissButton = { TextButton(onClick = aoCancelar) { Text("Cancelar") } },
    )
}
