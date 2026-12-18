package com.waspfiber.app

import android.location.Location
import android.Manifest
import android.content.pm.PackageManager
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.ArrowBack
import androidx.compose.material.icons.outlined.Add
import androidx.compose.material.icons.outlined.Edit
import androidx.compose.material.icons.outlined.DarkMode
import androidx.compose.material.icons.outlined.LightMode
import androidx.compose.material.icons.outlined.Map
import androidx.compose.material.icons.outlined.MyLocation
import androidx.compose.material.icons.outlined.Directions
import androidx.compose.material.icons.outlined.Delete
import androidx.compose.material.icons.outlined.Search
import androidx.compose.material.icons.outlined.Refresh
import androidx.compose.material.icons.outlined.MoreVert
import androidx.compose.material.icons.outlined.Info
import androidx.compose.material.icons.outlined.FileDownload
import androidx.compose.material.icons.outlined.Share
import androidx.compose.material.icons.outlined.Satellite
import androidx.compose.material.icons.outlined.WrongLocation
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.AssistChip
import androidx.compose.material3.AssistChipDefaults
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ExtendedFloatingActionButton
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SmallFloatingActionButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.ContextCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import org.osmdroid.util.GeoPoint

/** Mapa da cidade: os POPs, CEOs e CTOs nos pinos, a posicao do tecnico
 *  (GPS) e o "Equipamento aqui". */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun TelaMapa(cidade: Cidade, aoVoltar: () -> Unit,
             aoEquipamento: (ItemDiagrama?, GeoPoint?) -> Unit,
             aoFusoes: (ItemDiagrama) -> Unit,
             aoAlterarTracado: (Tracado) -> Unit = {},
             aoAlterarCabo: (ItemDiagrama, CaboLigado) -> Unit = { _, _ -> },
             aoNovoNoPoste: (ItemDiagrama) -> Unit = {},
             tratar: (ErroServidor) -> String) {
    val ctx = LocalContext.current
    val escopo = rememberCoroutineScope()
    var itens by remember { mutableStateOf<List<ItemDiagrama>?>(null) }
    var erro by remember { mutableStateOf("") }
    var escolhido by remember { mutableStateOf<ItemDiagrama?>(null) }
    var fonte by remember { mutableStateOf(Preferencias.fonteMapa(ctx)) }
    var recarregar by remember { mutableStateOf(0) }
    // ---------------- M0.38: tracados e KML/KMZ ----------------
    var tracados by remember { mutableStateOf<List<Tracado>>(emptyList()) }
    var tracadoEscolhido by remember { mutableStateOf<Tracado?>(null) }     // M0.39
    var menuAberto by remember { mutableStateOf(false) }
    var sobreMapa by remember { mutableStateOf(false) }
    var kmlLido by remember { mutableStateOf<Pair<String, Kml.Lido>?>(null) }
    var importando by remember { mutableStateOf<Triple<Int, Int, String>?>(null) }
    var cancelarImport by remember { mutableStateOf(false) }
    var resultadoImport by remember { mutableStateOf("") }
    var semLocalAberto by remember { mutableStateOf(false) }
    var corrigir by remember { mutableStateOf<ItemDiagrama?>(null) }
    var excluir by remember { mutableStateOf<ItemDiagrama?>(null) }   // M1.5
    var pontoNovo by remember { mutableStateOf<GeoPoint?>(null) }       // toque no mapa
    var grupo by remember { mutableStateOf<List<ItemDiagrama>>(emptyList()) } // pinos no mesmo lugar
    var caboEscolhido by remember { mutableStateOf<Pair<ItemDiagrama, CaboLigado>?>(null) }  // B0.48
    var aviso by remember { mutableStateOf("") }
    var buscando by remember { mutableStateOf(false) }       // M0.18: busca por nome
    var termo by remember { mutableStateOf("") }
    fun temPermissao() = listOf(Manifest.permission.ACCESS_FINE_LOCATION, Manifest.permission.ACCESS_COARSE_LOCATION)
        .any { ContextCompat.checkSelfPermission(ctx, it) == PackageManager.PERMISSION_GRANTED }
    var permitido by remember { mutableStateOf(temPermissao()) }
    val pedirPermissao = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestMultiplePermissions()) { r ->
        permitido = r.values.any { it }
        if (!permitido) aviso = "Sem GPS: toque no mapa onde fica o local, ou use \"Local aqui\" (centro do mapa)."
    }
    // ---------------- fotos do local (M0.36) ----------------
    var verFoto by remember { mutableStateOf<Pair<String, InfoImagem>?>(null) }
    var fotoDe by androidx.compose.runtime.saveable.rememberSaveable { mutableStateOf("") }
    fun toast(t: String) = android.widget.Toast.makeText(ctx, t, android.widget.Toast.LENGTH_LONG).show()
    /** troca a lista de fotos do local (no servidor ou na fila) e ja mostra */
    suspend fun mudarFotos(did: String, acao: suspend (List<InfoImagem>) -> Pair<List<InfoImagem>, Boolean>) {
        val atuais = itens?.firstOrNull { it.id == did }?.imagens ?: return
        try {
            val (nova, enviado) = acao(atuais)
            itens = itens?.map { if (it.id == did) it.copy(imagens = nova) else it }
            if (!enviado) toast("Sem internet: a foto fica no celular e sobe quando a conexão voltar.")
        } catch (e: ErroServidor) { toast(tratar(e)) }
    }
    // M0.37: observacao do item (todos os tipos)
    var editarObs by remember { mutableStateOf<ItemDiagrama?>(null) }
    suspend fun gravarObs(did: String, texto: String) {
        try {
            val (r, enviado) = Repo.observacaoDoLocal(cidade.id, did, texto)
            itens = itens?.map { if (it.id == did) it.copy(observacao = r[0], observacaoPor = r[1],
                                                            observacaoEm = r[2]) else it }
            if (!enviado) toast("Sem internet: a observação fica no celular e sobe quando a conexão voltar.")
        } catch (e: ErroServidor) { toast(tratar(e)) }
    }
    val anexador = rememberAnexador(aoPronta = { img ->
        val did = fotoDe
        if (did.isNotEmpty()) mudarFotos(did) { Repo.fotoDoLocal(cidade.id, did, it, img = img) }
    }, avisar = { toast(it) })

    // M0.17: explica antes de pedir o GPS (uma vez por abertura do app)
    var explicarGps by remember { mutableStateOf(!permitido && !PerguntaGps.feita) }

    val mapa = remember { MapaCampo() }
    val area = remember(cidade) { Municipios.achar(ctx, cidade.nome, cidade.uf)?.area }
    fun mostrarCidade() {
        if (area != null) mapa.enquadrar(listOf(GeoPoint(area[0], area[1]), GeoPoint(area[2], area[3])), margem = 0.08f)
    }
    var enquadrado by remember { mutableStateOf(false) }
    var carregouRede by remember { mutableStateOf(false) }
    var ultimaLeitura by remember { mutableStateOf<Location?>(null) }
    var primeiroGps by remember { mutableStateOf(true) }
    val ciclo = LocalLifecycleOwner.current
    DisposableEffect(ciclo, permitido) {
        val parado = Tipos.posicao(ctx, comRumo = false)
        val rumo = Tipos.posicao(ctx, comRumo = true)
        val gps = Gps(ctx) { l ->
            if (l.idadeMs() <= GPS_VALIDO_MS) {
                ultimaLeitura = l
                val p = GeoPoint(l.latitude, l.longitude)
                mapa.posicao = PinoMapa("gps", p, if (l.hasBearing()) rumo else parado, nivel = 0,
                    angulo = if (l.hasBearing()) l.bearing else 0f)
            }
        }
        val obs = LifecycleEventObserver { _, ev ->
            when (ev) {
                Lifecycle.Event.ON_RESUME -> {
                    val liberado = temPermissao()
                    if (liberado && permitido) gps.comecar()
                    permitido = liberado
                }
                Lifecycle.Event.ON_PAUSE -> gps.parar()
                else -> Unit
            }
        }
        ciclo.lifecycle.addObserver(obs)
        onDispose {
            ciclo.lifecycle.removeObserver(obs)
            gps.parar()
            mapa.posicao = null
            ultimaLeitura = null
        }
    }
    if (explicarGps) {
        AlertDialog(
            onDismissRequest = { explicarGps = false; PerguntaGps.feita = true },
            title = { Text("Usar a sua localização?") },
            text = { Text("O WaspFiber usa o GPS para mostrar onde você está no mapa e para " +
                          "cadastrar o local na posição exata da caixa. Sem GPS dá para marcar " +
                          "o ponto tocando no mapa.") },
            confirmButton = { TextButton(onClick = {
                explicarGps = false; PerguntaGps.feita = true
                pedirPermissao.launch(arrayOf(Manifest.permission.ACCESS_FINE_LOCATION,
                                                      Manifest.permission.ACCESS_COARSE_LOCATION))
            }) { Text("Permitir") } },
            dismissButton = { TextButton(onClick = { explicarGps = false; PerguntaGps.feita = true }) {
                Text("Agora não") } },
        )
    }
    LaunchedEffect(Unit) { mostrarCidade() }
    LaunchedEffect(recarregar, EstadoOffline.rodada, EstadoOffline.pendentes.size) {
        erro = ""
        carregouRede = false
        try { itens = Postes.resolver(Repo.diagramas(cidade.id)) } catch (e: ErroServidor) { erro = tratar(e) }
        tracados = try { Repo.tracados(cidade.id) } catch (e: ErroServidor) { emptyList() }
        carregouRede = true
    }

    // O poste representa também os equipamentos presos a ele.
    val visiveis = remember(itens) { itens.orEmpty().filter {
        it.lat != null && it.lon != null && it.poste.isEmpty() && it.juntoDe.isEmpty()
    } }
    /** Os ícones que ficam perto do marcador tocado na tela. */
    fun vizinhos(item: ItemDiagrama): List<ItemDiagrama> {
        val proj = mapa.projecao()
        val raio = 42 * ctx.resources.displayMetrics.density
        val a = proj(GeoPoint(item.lat!!, item.lon!!))
        return visiveis.filter {
            val b = proj(GeoPoint(it.lat!!, it.lon!!))
            val dx = (a.x - b.x).toFloat(); val dy = (a.y - b.y).toFloat()
            dx * dx + dy * dy <= raio * raio
        }.sortedWith(compareBy({ it.id != item.id }, { it.tipo }, { it.titulo }))
    }

    LaunchedEffect(itens, caboEscolhido, tracados, tracadoEscolhido) {
        val linhas = mutableListOf<LinhaMapa>()
        for (tr in tracados) {
            val cor = try { android.graphics.Color.parseColor(tr.cor.ifEmpty { Kml.COR_TRACADO }) }
                      catch (_: IllegalArgumentException) { 0xFFE2702A.toInt() }
            linhas += LinhaMapa(tr.pontos.map { GeoPoint(it.first, it.second) }, cor,
                if (tracadoEscolhido?.id == tr.id) 12f else 6f) {
                escolhido = null; grupo = emptyList(); pontoNovo = null; caboEscolhido = null
                tracadoEscolhido = tr
            }
        }
        // cabos entre locais: uma linha por cabo (os dois lados guardam a rota)
        val feitos = HashSet<String>()
        for (it0 in itens.orEmpty()) for (cabo in it0.cabos) {
            val chave = listOf(it0.id + "|" + cabo.id, cabo.destino + "|" + cabo.enlace.optString("cabo")).sorted().joinToString()
            if (!feitos.add(chave)) continue
            val pts = Enlaces.rota(cabo.enlace)
            if (pts.size < 2) continue
            val escolhidoAgora = caboEscolhido?.let { (o, c) -> o.id == it0.id && c.id == cabo.id } == true
            linhas += LinhaMapa(pts.map { GeoPoint(it.first, it.second) },
                if (escolhidoAgora) 0xFFF2B84B.toInt() else COR_CABO,
                if (escolhidoAgora) 12f else 8f) {
                escolhido = null; grupo = emptyList(); pontoNovo = null; tracadoEscolhido = null
                caboEscolhido = it0 to cabo
            }
        }
        mapa.linhas = linhas
    }

    LaunchedEffect(visiveis, escolhido, pontoNovo, Tema.sol) {
        val pinos = ArrayList<PinoMapa>()
        for (item in visiveis) {
            val marcado = item.id == escolhido?.id || escolhido?.poste == item.id || escolhido?.juntoDe == item.id
            pinos += PinoMapa("local:" + item.id, GeoPoint(item.lat!!, item.lon!!),
                Tipos.marcador(ctx, item.tipo, marcado, item.noLugar.size), item.titulo, if (marcado) 2 else 1) {
                pontoNovo = null; caboEscolhido = null; tracadoEscolhido = null
                val perto = vizinhos(item)
                if (item.tipo == "POSTE" && item.noLugar.isNotEmpty()) { grupo = emptyList(); escolhido = item }
                else if (perto.size > 1) { grupo = perto; escolhido = null }
                else { grupo = emptyList(); escolhido = item }
            }
        }
        pontoNovo?.let { p -> pinos += PinoMapa("novo", p, Tipos.marcador(ctx, "", true), nivel = 3) }
        mapa.pinos = pinos
    }

    LaunchedEffect(carregouRede, ultimaLeitura) {
        if (!carregouRede || itens == null) return@LaunchedEffect
        if (!enquadrado) {
            enquadrado = true
            val pontos = visiveis.map { GeoPoint(it.lat!!, it.lon!!) }.toMutableList()
            tracados.forEach { tr -> tr.pontos.forEach { pontos += GeoPoint(it.first, it.second) } }
            if (pontos.isEmpty()) mostrarCidade() else mapa.enquadrar(pontos)
        }
        val l = ultimaLeitura
        if (primeiroGps && l != null && l.idadeMs() <= GPS_VALIDO_MS) {
            primeiroGps = false
            if (visiveis.isEmpty() && tracados.isEmpty() &&
                (area == null || dentroDaArea(area, l.latitude, l.longitude)))
                mapa.localizar(GeoPoint(l.latitude, l.longitude))
        }
    }

    // M0.17: voltou do cadastro de um local novo -> mostra e abre o cartao dele
    LaunchedEffect(itens) {
        val id = EstadoOffline.recemCriado
        if (id.isEmpty()) return@LaunchedEffect
        val novo = itens?.firstOrNull { it.id == id } ?: return@LaunchedEffect
        EstadoOffline.recemCriado = ""
        grupo = emptyList(); pontoNovo = null; caboEscolhido = null; tracadoEscolhido = null
        escolhido = novo
        if (novo.lat != null && novo.lon != null) {
            enquadrado = true
            mapa.localizar(GeoPoint(novo.lat, novo.lon))
        }
    }

    /** M1.5: prende no poste um item que ja estava no mesmo lugar dele */
    fun prender(item: ItemDiagrama) {
        val poste = itens?.firstOrNull { it.id == item.juntoDe } ?: return
        escopo.launch {
            try {
                val d = Repo.abrir(cidade.id, item.id)
                Local.atualizar(d.conteudo, item.tipo, item.titulo, item.endereco, poste.lat, poste.lon, poste.id)
                val sv = Repo.salvar(cidade.id, item.id, d.conteudo, d.versao)
                aviso = "${item.titulo} preso no poste ${poste.titulo}" +
                        if (sv.enviado) "." else " (salvo no celular, envia quando tiver internet)."
                recarregar++
            } catch (e: ErroServidor) { aviso = tratar(e) }
        }
    }

    fun trocarFonte() {
        fonte = if (fonte == "mapa") "satelite" else "mapa"
        Preferencias.guardarFonteMapa(ctx, fonte)
    }

    /** M1.5: so a leitura de agora (ate 5 s). Sem leitura recente: null, nunca uma posicao velha. */
    fun leituraAgora(): Location? = if (permitido) ultimaLeitura?.takeIf { it.idadeMs() <= GPS_VALIDO_MS } else null
    fun minhaPosicao(): GeoPoint? = leituraAgora()?.let { GeoPoint(it.latitude, it.longitude) }

    val escolherKml = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) escopo.launch {
            try { kmlLido = ImportarKml.lerArquivo(ctx, uri) }
            catch (e: Kml.ErroKml) { toast(e.message ?: "Arquivo inválido.") }
            catch (e: Exception) { toast("Não consegui ler o arquivo: ${e.message}") }
        }
    }

    val semLocal = itens.orEmpty().filter { it.lat == null }

    if (sobreMapa) {
        val abrir = androidx.compose.ui.platform.LocalUriHandler.current
        fun consultar(url: String) {
            try { abrir.openUri(url) }
            catch (_: IllegalArgumentException) { toast("Nenhum navegador disponível.") }
        }
        AlertDialog(
            onDismissRequest = { sobreMapa = false },
            title = { Text("Sobre o mapa") },
            text = { Column {
                Text("O WaspFiber usa o Google Maps para exibir o mapa online. " +
                    "Os equipamentos e cabos são dados da sua rede. Use coordenadas próprias " +
                    "ou levantamentos de campo para cadastrá-los.")
                Spacer(Modifier.height(8.dp))
                Text("O mapa de ruas baixado usa dados do OpenStreetMap e funciona sem internet.")
                TextButton(onClick = { consultar("https://www.google.com/intl/pt-BR/help/terms_maps/") }) {
                    Text("Termos do Google Maps")
                }
                TextButton(onClick = { consultar("https://policies.google.com/privacy?hl=pt-BR") }) {
                    Text("Privacidade do Google")
                }
            } },
            confirmButton = { TextButton(onClick = { sobreMapa = false }) { Text("Fechar") } }
        )
    }

    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        topBar = { Column {
            TopAppBar(
                navigationIcon = { IconButton(onClick = aoVoltar) { Icon(Icons.AutoMirrored.Outlined.ArrowBack, "Voltar") } },
                title = {
                    Column {
                        Text(cidade.titulo, style = MaterialTheme.typography.titleLarge, maxLines = 1,
                             overflow = androidx.compose.ui.text.style.TextOverflow.Ellipsis)
                        val n = itens?.size ?: 0
                        Text(quantos(n, "local", "locais"), fontSize = 12.sp,
                             color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                },
                actions = {
                    IconButton(onClick = { buscando = !buscando; termo = "" }) {
                        Icon(Icons.Outlined.Search, "Buscar local")
                    }
                    IconButton(onClick = { trocarFonte() }) {
                        Icon(if (fonte == "mapa") Icons.Outlined.Satellite else Icons.Outlined.Map,
                             if (fonte == "mapa") "Satélite" else "Mapa")
                    }
                    Box {
                        IconButton(onClick = { menuAberto = true }) { Icon(Icons.Outlined.MoreVert, "Mais") }
                        DropdownMenu(expanded = menuAberto, onDismissRequest = { menuAberto = false }) {
                            DropdownMenuItem(
                                text = { Text(if (Tema.sol) "Tema escuro" else "Tema Prancheta (claro)") },
                                leadingIcon = { Icon(if (Tema.sol) Icons.Outlined.DarkMode else Icons.Outlined.LightMode, null) },
                                onClick = { menuAberto = false; Tema.alternar(ctx) })
                            DropdownMenuItem(text = { Text("Atualizar") },
                                             leadingIcon = { Icon(Icons.Outlined.Refresh, null) },
                                             onClick = {
                                                 menuAberto = false
                                                 if (!mapa.google) mapa.tentarGoogle()
                                                 enquadrado = false
                                                 recarregar++
                                             })
                            DropdownMenuItem(text = { Text("Importar KML/KMZ") },
                                             leadingIcon = { Icon(Icons.Outlined.FileDownload, null) },
                                             onClick = { menuAberto = false; escolherKml.launch(arrayOf("*/*")) })
                            DropdownMenuItem(text = { Text("Exportar KMZ") },
                                             leadingIcon = { Icon(Icons.Outlined.Share, null) },
                                             onClick = {
                                                 menuAberto = false
                                                 try {
                                                     val n = ImportarKml.compartilhar(ctx, cidade, itens.orEmpty(), tracados)
                                                     if (n == 0 && tracados.isEmpty()) toast("Nada com localização para exportar.")
                                                 } catch (e: Exception) { toast("Não consegui gerar o KMZ: ${e.message}") }
                                             })
                            if (BuildConfig.MAPS_CONFIGURADO) DropdownMenuItem(
                                text = { Text("Sobre o mapa") },
                                leadingIcon = { Icon(Icons.Outlined.Info, null) },
                                onClick = { menuAberto = false; sobreMapa = true })
                        }
                    }
                },
                colors = TopAppBarDefaults.topAppBarColors(containerColor = MaterialTheme.colorScheme.surface),
            )
            if (buscando) Column(Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.surface)
                                     .padding(horizontal = 12.dp, vertical = 6.dp)) {
                val foco = remember { androidx.compose.ui.focus.FocusRequester() }
                LaunchedEffect(Unit) { foco.requestFocus() }
                androidx.compose.material3.OutlinedTextField(termo, { termo = it }, singleLine = true,
                    placeholder = { Text("Nome ou endereço do local") },
                    leadingIcon = { Icon(Icons.Outlined.Search, null) },
                    modifier = Modifier.fillMaxWidth().focusRequester(foco))
                val achados = buscarLocais(itens.orEmpty(), termo)
                if (termo.isNotBlank() && achados.isEmpty())
                    Text("Nenhum local com \"${termo.trim()}\".", fontSize = 13.sp,
                         color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(8.dp))
                for (achado in achados.take(6)) Row(
                    Modifier.fillMaxWidth().clickable {
                        buscando = false; termo = ""
                        grupo = emptyList(); pontoNovo = null; caboEscolhido = null; tracadoEscolhido = null
                        escolhido = achado
                        val la = achado.lat; val lo = achado.lon
                        if (la != null && lo != null)
                            mapa.localizar(GeoPoint(la, lo))
                        else aviso = "${achado.titulo} ainda não tem localização."
                    }.padding(vertical = 10.dp, horizontal = 6.dp),
                    verticalAlignment = Alignment.CenterVertically) {
                    Selo(achado.tipo)
                    Spacer(Modifier.width(10.dp))
                    Column(Modifier.weight(1f)) {
                        Text(achado.titulo, fontSize = 15.sp, maxLines = 1)
                        if (achado.endereco.isNotEmpty()) Text(achado.endereco, fontSize = 12.sp, maxLines = 1,
                            color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                }
            }
            FaixaOffline()
        } },
        floatingActionButton = {
            // M1.1: o cartao do tracado tambem esconde os botoes (cobriam o "Alterar traçado")
            if (escolhido == null && grupo.isEmpty() && pontoNovo == null && caboEscolhido == null &&
                tracadoEscolhido == null) Column(horizontalAlignment = Alignment.End,
                                          verticalArrangement = Arrangement.spacedBy(12.dp)) {
                SmallFloatingActionButton(containerColor = MaterialTheme.colorScheme.surface,
                                          contentColor = MaterialTheme.colorScheme.primary,
                                          onClick = {
                    val p = minhaPosicao()
                    if (p != null) mapa.localizar(p)
                    else if (!permitido) explicarGps = true
                    else aviso = "Procurando o GPS... (ligue a localização do celular)"
                }) { Icon(Icons.Outlined.MyLocation, "Minha posição") }
                ExtendedFloatingActionButton(
                    // M1.5: com GPS permitido, o cadastro abre lendo o GPS na hora (com ou sem internet);
                    // sem permissao continua sendo o centro do mapa
                    onClick = {
                        val centro = mapa.centro
                        if (permitido) aoEquipamento(null, null)
                        else if (centro != null) aoEquipamento(null, centro)
                        else toast("Aguarde o mapa carregar para marcar o local.")
                    },
                    containerColor = MaterialTheme.colorScheme.primary,
                    contentColor = MaterialTheme.colorScheme.onPrimary,
                    icon = { Icon(Icons.Outlined.Add, null) },
                    text = { Text("Local aqui") })
            }
        },
    ) { pad ->
        Box(Modifier.fillMaxSize().padding(pad)) {
            MostrarMapa(mapa, fonte, Modifier.fillMaxSize()) { p ->
                if (escolhido != null || grupo.isNotEmpty() || pontoNovo != null || caboEscolhido != null ||
                    tracadoEscolhido != null) {
                    escolhido = null; grupo = emptyList(); pontoNovo = null
                    caboEscolhido = null; tracadoEscolhido = null
                } else pontoNovo = p
            }
            Column(Modifier.align(Alignment.TopStart).padding(10.dp)) {
                if (semLocal.isNotEmpty()) {
                    AssistChip(onClick = { semLocalAberto = true },
                               label = { Text("${semLocal.size} sem localização") },
                               colors = AssistChipDefaults.assistChipColors(
                                   containerColor = MaterialTheme.colorScheme.surface,
                                   labelColor = MaterialTheme.colorScheme.onSurface),
                               leadingIcon = { Icon(Icons.Outlined.WrongLocation, null,
                                                    tint = MaterialTheme.colorScheme.tertiary) })
                }
                if (erro.isNotEmpty()) Card(colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
                    Row(Modifier.padding(10.dp), verticalAlignment = Alignment.CenterVertically) {
                        Text(erro, color = MaterialTheme.colorScheme.error, fontSize = 13.sp,
                             modifier = Modifier.weight(1f, fill = false))
                        TextButton(onClick = { recarregar++ }) { Text("Tentar de novo") }
                    }
                }
                if (aviso.isNotEmpty()) Card(colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
                    Text(aviso, fontSize = 13.sp, modifier = Modifier.padding(10.dp))
                }
            }
            // Deixa o crédito do SDK ou da base local visível mesmo com a ficha aberta.
            val margem = if (mapa.google) 48.dp else
                with(androidx.compose.ui.platform.LocalDensity.current) { 14.sp.toDp() } + 10.dp
            val ficha = Modifier.align(Alignment.BottomCenter)
                .padding(start = 10.dp, top = 10.dp, end = 10.dp, bottom = margem)
            if (escolhido == null && grupo.isNotEmpty()) {
                Card(ficha.fillMaxWidth(),
                     colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
                    Column(Modifier.padding(vertical = 10.dp)) {
                        Text("${grupo.size} equipamentos neste local", fontSize = 15.sp,
                             modifier = Modifier.padding(horizontal = 16.dp, vertical = 4.dp))
                        LazyColumn(Modifier.heightIn(max = 300.dp)) {
                            items(grupo, key = { it.id }) { item ->
                                TextButton(onClick = { escolhido = item; grupo = emptyList() },
                                           modifier = Modifier.fillMaxWidth()) {
                                    IconeTipo(item.tipo)
                                    Spacer(Modifier.width(10.dp))
                                    Selo(item.tipo)
                                    Text(item.titulo, modifier = Modifier.weight(1f),
                                         color = MaterialTheme.colorScheme.onSurface)
                                }
                            }
                        }
                    }
                }
            }
            caboEscolhido?.let { (origemItem, cabo) ->
                val outroItem = itens.orEmpty().firstOrNull { it.id == cabo.destino }
                Card(ficha.fillMaxWidth(),
                     colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
                    Column(Modifier.padding(16.dp)) {
                        Text(cabo.nome, fontSize = 17.sp)
                        Text("${cabo.fibras} fibras  •  ${formatarMetros(cabo.metros)}", fontSize = 13.sp,
                             color = MaterialTheme.colorScheme.onSurfaceVariant)
                        Text("${origemItem.titulo}  ↔  ${outroItem?.titulo ?: cabo.enlace.optString("titulo")}",
                             fontSize = 13.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        Spacer(Modifier.height(12.dp))
                        Button(onClick = { caboEscolhido = null; aoAlterarCabo(origemItem, cabo) },
                               modifier = Modifier.fillMaxWidth()) { Text("Alterar traçado") }
                        Spacer(Modifier.height(8.dp))
                        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                            OutlinedButton(onClick = { caboEscolhido = null; aoFusoes(origemItem) },
                                           modifier = Modifier.weight(1f)) { Text(origemItem.titulo, maxLines = 1) }
                            OutlinedButton(onClick = {
                                caboEscolhido = null
                                aoFusoes(outroItem ?: itemMinimo(cabo.destino, cabo.enlace.optString("titulo")))
                            }, modifier = Modifier.weight(1f)) {
                                Text(outroItem?.titulo ?: cabo.enlace.optString("titulo"), maxLines = 1)
                            }
                        }
                    }
                }
            }
            tracadoEscolhido?.takeIf { escolhido == null && caboEscolhido == null && pontoNovo == null }?.let { tr ->
                Card(ficha.fillMaxWidth(),
                     colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
                    Column(Modifier.padding(16.dp)) {
                        Text(tr.nome, fontSize = 17.sp)
                        val info: String = "Traçado  •  " + formatarMetros(Enlaces.distancia(tr.pontos)) +
                            (if (tr.pasta.isNotEmpty()) "  •  " + tr.pasta else "")
                        Text(info, fontSize = 13.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        if (tr.obs.isNotEmpty()) Text(tr.obs, fontSize = 13.sp, maxLines = 3,
                                                      color = MaterialTheme.colorScheme.onSurfaceVariant)
                        Spacer(Modifier.height(12.dp))
                        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                            OutlinedButton(onClick = { tracadoEscolhido = null }, modifier = Modifier.weight(1f)) {
                                Text("Fechar")
                            }
                            Button(onClick = { tracadoEscolhido = null; aoAlterarTracado(tr) },
                                   modifier = Modifier.weight(1f)) { Text("Alterar traçado") }
                        }
                    }
                }
            }
            pontoNovo?.let { p ->
                Card(ficha.fillMaxWidth(),
                     colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
                    Column(Modifier.padding(16.dp)) {
                        Text("Novo local neste ponto?", fontSize = 17.sp)
                        Text("%.6f, %.6f".format(p.latitude, p.longitude), fontSize = 13.sp,
                             color = MaterialTheme.colorScheme.onSurfaceVariant)
                        Spacer(Modifier.height(12.dp))
                        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                            OutlinedButton(onClick = { pontoNovo = null }, modifier = Modifier.weight(1f)) {
                                Text("Cancelar")
                            }
                            Button(onClick = { pontoNovo = null; aoEquipamento(null, p) },
                                   modifier = Modifier.weight(1f)) { Text("Cadastrar aqui") }
                        }
                    }
                }
            }
            escolhido?.let { item0 ->
                // a lista pode ter sido recarregada (fotos novas, envio da fila): vale a atual
                val item = itens?.firstOrNull { it.id == item0.id } ?: item0
                CartaoEquipamento(item, ficha,
                                  todos = itens.orEmpty(),
                                  aoEscolher = { escolhido = it },
                                  aoNovoNoPoste = { aoNovoNoPoste(item) },
                                  aoPrender = { prender(item) },
                                  aoDetalhes = { aoEquipamento(item, null) },
                                  aoCorrigir = { corrigir = item },
                                  aoExcluir = { excluir = item },
                                  aoFusoes = { aoFusoes(item) },
                                  aoObservacao = { editarObs = item },
                                  fotos = {
                                      CartaoImagens(item.imagens, anexador.preparando(),
                                                    aoCamera = { fotoDe = item.id; anexador.tirarFoto() },
                                                    aoGaleria = { fotoDe = item.id; anexador.galeria() },
                                                    aoVer = { verFoto = item.id to it },
                                                    modifier = Modifier.fillMaxWidth().padding(top = 8.dp))
                                  })
            }
        }
    }

    kmlLido?.let { (nomeArq, lido) ->
        if (lido.pontos.isEmpty() && lido.linhas.isEmpty()) {
            kmlLido = null
            toast("Não há pontos nem linhas neste arquivo.")
        } else DialogoImportarKml(nomeArq, lido, itens.orEmpty().map { it.titulo }.toSet(),
                                  aoCancelar = { kmlLido = null }) { escolhas, comTr, pular ->
            kmlLido = null
            cancelarImport = false
            importando = Triple(0, 1, "Preparando...")
            escopo.launch {
                val postesAtuais = itens.orEmpty().filter { it.tipo == "POSTE" }
                    .map { Kml.PosteConhecido(it.id, it.titulo, it.lat, it.lon) }
                val r = ImportarKml.importar(cidade, lido, escolhas, comTr, pular, itens.orEmpty().map { it.titulo }.toSet(),
                                             tracados, postesAtuais, { cancelarImport }) { f, t, txt -> importando = Triple(f, t, txt) }
                importando = null
                enquadrado = false; recarregar++
                val partes = ArrayList<String>()
                partes.add(quantos(r.criados, "item", "itens") + " no mapa")
                if (comTr) partes.add(quantos(r.tracados, "traçado"))
                if (r.pulados > 0) partes.add("${r.pulados} pulados (já existiam)")
                if (r.parou.isNotEmpty()) partes.add(r.parou)
                if (r.falhas.isNotEmpty()) partes.add("Não entraram:\n" + r.falhas.take(8).joinToString("\n"))
                resultadoImport = partes.joinToString("\n")
            }
        }
    }
    importando?.let { (f, t, txt) -> DialogoProgresso(txt, f, t) { cancelarImport = true } }
    if (resultadoImport.isNotEmpty()) AlertDialog(
        onDismissRequest = { resultadoImport = "" },
        title = { Text("Importado") }, text = { Text(resultadoImport) },
        confirmButton = { TextButton(onClick = { resultadoImport = "" }) { Text("OK") } })

    editarObs?.let { item ->
        var campo by remember(item.id) { mutableStateOf(androidx.compose.ui.text.input.TextFieldValue(item.observacao, androidx.compose.ui.text.TextRange(item.observacao.length))) }
        val texto = campo.text
        AlertDialog(
            onDismissRequest = { editarObs = null },
            title = { Text("Observação · ${item.titulo}") },
            text = {
                Column {
                    androidx.compose.material3.OutlinedTextField(campo, { if (it.text.length <= 4000) campo = it },
                        placeholder = { Text("O que encontrou, acesso, referência, o que falta fazer") },
                        minLines = 4, maxLines = 10, modifier = Modifier.fillMaxWidth())
                    if (item.observacaoPor.isNotEmpty() || item.observacaoEm.isNotEmpty())
                        Text("Última alteração: " + listOf(item.observacaoPor, item.observacaoEm)
                                 .filter { it.isNotEmpty() }.joinToString(" em "),
                             fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant,
                             modifier = Modifier.padding(top = 6.dp))
                }
            },
            confirmButton = { TextButton(onClick = {
                editarObs = null
                if (texto.trim() != item.observacao.trim()) escopo.launch { gravarObs(item.id, texto.trim()) }
            }) { Text("Salvar") } },
            dismissButton = { TextButton(onClick = { editarObs = null }) { Text("Cancelar") } },
        )
    }

    verFoto?.let { (did, img) ->
        VerImagem(img, aoFechar = { verFoto = null }, aoRemover = {
            verFoto = null
            escopo.launch { mudarFotos(did) { Repo.fotoDoLocal(cidade.id, did, it, idRemover = img.id) } }
        })
    }

    if (semLocalAberto) {
        AlertDialog(
            onDismissRequest = { semLocalAberto = false },
            title = { Text("Sem localização no mapa") },
            text = {
                LazyColumn(Modifier.heightIn(max = 360.dp)) {
                    items(semLocal, key = { it.id }) { item ->
                        TextButton(onClick = { semLocalAberto = false; aoEquipamento(item, minhaPosicao()) },
                                   modifier = Modifier.fillMaxWidth()) {
                            IconeTipo(item.tipo)
                            Spacer(Modifier.width(10.dp))
                            Text(item.titulo, modifier = Modifier.weight(1f))
                        }
                    }
                }
            },
            confirmButton = { TextButton(onClick = { semLocalAberto = false }) { Text("Fechar") } },
        )
    }
    excluir?.let { item ->
        PerguntaExcluir(item, aoCancelar = { excluir = null }, aoConfirmar = {
            excluir = null
            escopo.launch {
                try {
                    val foi = excluirLocal(cidade, item)
                    // "Excluído: Falha 27" (antes "Falha 27 excluído" parecia erro)
                    aviso = "Excluído: ${item.titulo}" +
                            if (foi) "" else " (sem internet: sai do servidor quando a internet voltar)"
                    escolhido = null
                    recarregar++
                } catch (e: ErroServidor) { aviso = textoErroExcluir(e, tratar) }
            }
        })
    }
    corrigir?.let { item ->
        // M1.5: relê o GPS a cada segundo enquanto a pergunta esta aberta
        var tique by remember { mutableIntStateOf(0) }
        LaunchedEffect(item.id) { while (true) { delay(1000); tique++ } }
        val leitura = remember(tique) { leituraAgora() }
        val p = leitura?.let { GeoPoint(it.latitude, it.longitude) }
        val precisao = leitura?.accuracy
        AlertDialog(
            onDismissRequest = { corrigir = null },
            title = { Text("Corrigir a localização") },
            text = {
                val poste = itens?.firstOrNull { it.id == item.poste }
                if (poste != null) Text("${item.titulo} está preso no poste ${poste.titulo}: a localização é a do poste. " +
                                        "Corrija a posição do poste (ou tire do poste em Detalhes).")
                else Text(if (p == null) "Ainda sem sinal de GPS. Espere uns segundos (ligue a localização do celular)."
                     else "Colocar ${item.titulo} na sua posição atual?\n\n" +
                         "%.6f, %.6f".format(p.latitude, p.longitude) +
                         (precisao?.let { "\nPrecisao do GPS: ±%.0f m".format(it) } ?: ""))
            },
            confirmButton = {
                TextButton(enabled = p != null && item.poste.isEmpty(), onClick = {
                    corrigir = null
                    escopo.launch {
                        try {
                            val d = Repo.abrir(cidade.id, item.id)
                            Local.atualizar(d.conteudo, item.tipo,
                                            item.titulo, item.endereco, p!!.latitude, p.longitude)
                            val sv = Repo.salvar(cidade.id, item.id, d.conteudo, d.versao)
                            aviso = "Localização de ${item.titulo} corrigida" +
                                    if (sv.enviado) "." else " (salva no celular, envia quando tiver internet)."
                            escolhido = null
                            recarregar++
                        } catch (e: ErroServidor) { aviso = tratar(e) }
                    }
                }) { Text("Corrigir") }
            },
            dismissButton = { TextButton(onClick = { corrigir = null }) { Text("Cancelar") } },
        )
    }
}

@Composable
fun IconeTipo(tipo: String, tamanho: Int = 22) {
    val id = Tipos.icones[tipo]
    val cor = Color(Tipos.corDoTipo(tipo, Tema.sol))
    if (id != null) Icon(painterResource(id), tipo, tint = cor, modifier = Modifier.size(tamanho.dp))
    else Icon(Icons.Outlined.Edit, null, tint = cor, modifier = Modifier.size(tamanho.dp))
}

@Composable
fun Selo(tipo: String) {
    if (tipo.isEmpty()) return
    androidx.compose.material3.Surface(color = MaterialTheme.colorScheme.surfaceVariant,
        shape = MaterialTheme.shapes.extraSmall, modifier = Modifier.padding(end = 8.dp)) {
        Text(tipo, color = MaterialTheme.colorScheme.onSurfaceVariant,
             style = MaterialTheme.typography.labelSmall, maxLines = 1,
             modifier = Modifier.padding(horizontal = 8.dp, vertical = 3.dp))
    }
}

@Composable
private fun CartaoEquipamento(item: ItemDiagrama, modifier: Modifier,
                              aoDetalhes: () -> Unit, aoCorrigir: () -> Unit, aoFusoes: () -> Unit,
                              aoObservacao: () -> Unit = {}, fotos: @Composable () -> Unit = {},
                              todos: List<ItemDiagrama> = emptyList(), aoEscolher: (ItemDiagrama) -> Unit = {},
                              aoNovoNoPoste: () -> Unit = {}, aoPrender: () -> Unit = {},
                              aoExcluir: () -> Unit = {}) {
    // Um poste pode reunir muitos locais. Mantém o fim da ficha acessível
    // inclusive em paisagem e com o tamanho de fonte ampliado.
    val rolagem = androidx.compose.runtime.key(item.id) { rememberScrollState() }
    Card(modifier = modifier.fillMaxWidth(), shape = MaterialTheme.shapes.large,
         elevation = CardDefaults.cardElevation(defaultElevation = 4.dp),
         colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
        Column(Modifier.verticalScroll(rolagem).padding(horizontal = 16.dp, vertical = 12.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Box(Modifier.size(42.dp).background(Color(Tipos.corDoTipo(item.tipo, Tema.sol)).copy(alpha = 0.12f),
                    MaterialTheme.shapes.small), contentAlignment = Alignment.Center) {
                    IconeTipo(item.tipo, 24)
                }
                Spacer(Modifier.width(12.dp))
                Column(Modifier.weight(1f)) {
                    Text(Tipos.rotulo(item.tipo), style = MaterialTheme.typography.labelMedium,
                         color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Text(item.titulo, style = MaterialTheme.typography.titleLarge)
                }
                IconButton(onClick = aoExcluir) {
                    Icon(Icons.Outlined.Delete, "Excluir", tint = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
            if (item.endereco.isNotEmpty()) Text(item.endereco, fontSize = 13.sp,
                color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(top = 4.dp))
            // M1.5: preso num poste - toque leva ao poste
            todos.firstOrNull { it.id == item.poste }?.let { poste ->
                androidx.compose.material3.Surface(onClick = { aoEscolher(poste) }, color = Color.Transparent,
                                                   modifier = Modifier.padding(top = 4.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        IconeTipo("POSTE", 16); Spacer(Modifier.width(6.dp))
                        Text("No poste ${poste.titulo} (a localização é a do poste)", fontSize = 13.sp)
                    }
                }
            }
            todos.firstOrNull { it.id == item.juntoDe }?.let { poste ->
                Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(top = 4.dp)) {
                    androidx.compose.material3.Surface(onClick = { aoEscolher(poste) }, color = Color.Transparent,
                                                       modifier = Modifier.weight(1f)) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            IconeTipo("POSTE", 16); Spacer(Modifier.width(6.dp))
                            Text("No mesmo lugar do poste ${poste.titulo} (sem vínculo)", fontSize = 13.sp)
                        }
                    }
                    if (item.tipo in Tipos.noPoste) TextButton(onClick = aoPrender) { Text("Prender") }
                }
            }
            // M1.5: o poste nao tem diagrama - mostra o que esta preso nele
            if (item.tipo == "POSTE") {
                val presos = item.noPoste.mapNotNull { id -> todos.firstOrNull { it.id == id } }
                val juntos = item.noLocal.mapNotNull { id -> todos.firstOrNull { it.id == id } }
                Text(if (presos.isEmpty() && juntos.isEmpty()) "Nenhum equipamento neste poste"
                     else "Equipamentos neste poste (${presos.size + juntos.size})",
                     fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant,
                     modifier = Modifier.padding(top = 8.dp))
                for (e in presos + juntos) androidx.compose.material3.Surface(onClick = { aoEscolher(e) },
                        shape = RoundedCornerShape(8.dp), color = MaterialTheme.colorScheme.surfaceVariant,
                        modifier = Modifier.fillMaxWidth().padding(top = 6.dp)) {
                    Row(Modifier.padding(horizontal = 12.dp, vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                        IconeTipo(e.tipo, 20); Spacer(Modifier.width(10.dp))
                        Selo(if (e.semDiagrama) Tipos.rotulo(e.tipo).uppercase() else e.tipo)
                        Text(e.titulo, fontSize = 15.sp, modifier = Modifier.weight(1f))
                        if (e.juntoDe.isNotEmpty()) Text("sem vínculo", fontSize = 11.sp,
                                                         color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                }
                OutlinedButton(onClick = aoNovoNoPoste, modifier = Modifier.fillMaxWidth().padding(top = 8.dp)) {
                    Text("Adicionar equipamento no poste")
                }
            }
            if (!item.semDiagrama)
                Text(quantos(item.equipamentos, "equipamento") + "  ·  " + quantos(item.fusoes, "fusão", "fusões") +
                     (if (item.alteradoPor.isNotEmpty()) "  ·  por ${item.alteradoPor}" else ""),
                     style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            // M0.37: observacao (toque pra escrever / editar)
            androidx.compose.material3.Surface(onClick = aoObservacao, shape = RoundedCornerShape(8.dp),
                color = MaterialTheme.colorScheme.surfaceVariant,
                modifier = Modifier.fillMaxWidth().padding(top = 8.dp)) {
                Column(Modifier.padding(horizontal = 12.dp, vertical = 6.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text("Observação", style = MaterialTheme.typography.titleSmall, color = MaterialTheme.colorScheme.onSurface,
                             modifier = Modifier.weight(1f))
                        Icon(Icons.Outlined.Edit, "Editar observação", Modifier.size(16.dp),
                             tint = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                    Text(item.observacao.ifEmpty { "Toque para escrever" }, style = MaterialTheme.typography.bodyMedium, maxLines = 4,
                         overflow = androidx.compose.ui.text.style.TextOverflow.Ellipsis,
                         color = if (item.observacao.isEmpty()) MaterialTheme.colorScheme.onSurfaceVariant
                                 else MaterialTheme.colorScheme.onSurface)
                    if (item.observacaoEm == "aguardando envio")
                        Text("aguardando envio", fontSize = 11.sp, color = MaterialTheme.colorScheme.tertiary)
                }
            }
            fotos()
            Spacer(Modifier.height(8.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                // M0.18: "Como chegar" abre a navegação do celular até o local
                // (corrigir a posição continua em Detalhes > Usar minha posição)
                val ctxNav = LocalContext.current
                OutlinedButton(onClick = {
                    val lat = item.lat; val lon = item.lon
                    if (lat != null && lon != null) {
                        val uri = android.net.Uri.parse("geo:0,0?q=%f,%f(%s)".format(java.util.Locale.US, lat, lon,
                                                                                     android.net.Uri.encode(item.titulo)))
                        try { ctxNav.startActivity(android.content.Intent(android.content.Intent.ACTION_VIEW, uri)) }
                        catch (e: android.content.ActivityNotFoundException) {
                            android.widget.Toast.makeText(ctxNav, "Nenhum app de mapas/navegação instalado.",
                                                          android.widget.Toast.LENGTH_LONG).show()
                        }
                    } else aoCorrigir()
                }, modifier = Modifier.weight(1f)) {
                    Icon(if (item.lat != null) Icons.Outlined.Directions else Icons.Outlined.MyLocation, null, Modifier.size(18.dp))
                    Spacer(Modifier.width(6.dp)); Text(if (item.lat != null) "Como chegar" else "Marcar posição")
                }
                OutlinedButton(onClick = aoDetalhes, modifier = Modifier.weight(1f)) { Text("Detalhes") }
            }
            if (!item.semDiagrama) {
                Spacer(Modifier.height(4.dp))
                Button(onClick = aoFusoes, shape = MaterialTheme.shapes.medium,
                       modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp)) { Text("Diagrama de fusão") }
            }
        }
    }
}

/** M0.17: a explicacao do GPS aparece uma vez por abertura do app */
private object PerguntaGps { var feita = false }

/** M0.18: locais cujo nome ou endereco tem o termo (sem diferenciar acento/maiuscula) */
fun buscarLocais(itens: List<ItemDiagrama>, termo: String): List<ItemDiagrama> {
    fun norm(s: String) = java.text.Normalizer.normalize(s, java.text.Normalizer.Form.NFD)
        .replace(Regex("\\p{M}+"), "").lowercase().trim()
    val t = norm(termo)
    if (t.isEmpty()) return emptyList()
    return itens.filter { norm(it.titulo).contains(t) || norm(it.endereco).contains(t) }
        .sortedWith(compareBy({ !norm(it.titulo).startsWith(t) }, { it.titulo }))
}
