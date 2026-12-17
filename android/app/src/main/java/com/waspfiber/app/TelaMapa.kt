package com.waspfiber.app

import android.location.Location
import android.Manifest
import android.content.pm.PackageManager
import android.graphics.drawable.BitmapDrawable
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
import androidx.compose.ui.platform.LocalLifecycleOwner
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.content.ContextCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import org.osmdroid.events.MapEventsReceiver
import org.osmdroid.util.BoundingBox
import org.osmdroid.util.GeoPoint
import org.osmdroid.views.CustomZoomButtonsController
import org.osmdroid.views.MapView
import org.osmdroid.views.overlay.MapEventsOverlay
import org.osmdroid.views.overlay.Marker
import org.osmdroid.views.overlay.Polyline
import org.osmdroid.views.overlay.mylocation.GpsMyLocationProvider
import org.osmdroid.views.overlay.mylocation.MyLocationNewOverlay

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
    var permitido by remember {
        mutableStateOf(ContextCompat.checkSelfPermission(ctx, Manifest.permission.ACCESS_FINE_LOCATION)
                       == PackageManager.PERMISSION_GRANTED)
    }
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

    // ---------------- mapa (osmdroid) ----------------
    val mapa = remember {
        MapView(ctx).apply {
            setMultiTouchControls(true)
            zoomController.setVisibility(CustomZoomButtonsController.Visibility.NEVER)
            minZoomLevel = 3.0
            MapaOffline.aplicar(this, ctx, fonte)
            controller.setZoom(5.0)
            controller.setCenter(GeoPoint(-7.2, -36.5))
            // M0.11: ja abre na cidade (lista de municipios); os equipamentos ajustam depois
            Municipios.achar(ctx, cidade.nome, cidade.uf)?.let { irParaArea(this, it.area) }
            overlays.add(MapEventsOverlay(object : MapEventsReceiver {
                override fun singleTapConfirmedHelper(p: GeoPoint?): Boolean {
                    // 1o toque fecha o que estiver aberto; num mapa "limpo", marca o ponto
                    // pra cadastrar um equipamento ali
                    if (escolhido != null || grupo.isNotEmpty() || pontoNovo != null || caboEscolhido != null ||
                        tracadoEscolhido != null) {
                        escolhido = null; grupo = emptyList(); pontoNovo = null; caboEscolhido = null; tracadoEscolhido = null
                    } else pontoNovo = p
                    return true
                }
                override fun longPressHelper(p: GeoPoint?): Boolean = false
            }))
        }
    }
    val eu = remember {
        MyLocationNewOverlay(GpsMyLocationProvider(ctx), mapa).apply {
            setPersonIcon(Tipos.posicao(ctx, comRumo = false))
            setDirectionIcon(Tipos.posicao(ctx, comRumo = true))
            setPersonAnchor(0.5f, 0.5f)
            setDirectionAnchor(0.5f, 0.5f)
        }
    }
    var enquadrado by remember { mutableStateOf(false) }
    val ciclo = LocalLifecycleOwner.current
    DisposableEffect(ciclo) {
        val obs = LifecycleEventObserver { _, ev ->
            when (ev) {
                Lifecycle.Event.ON_RESUME -> { mapa.onResume(); if (permitido) eu.enableMyLocation() }
                Lifecycle.Event.ON_PAUSE -> { mapa.onPause(); eu.disableMyLocation() }
                else -> {}
            }
        }
        ciclo.lifecycle.addObserver(obs)
        mapa.onResume()
        onDispose { ciclo.lifecycle.removeObserver(obs); eu.disableMyLocation(); mapa.onDetach() }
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
    LaunchedEffect(permitido) {
        if (permitido) {
            eu.enableMyLocation()
            if (!mapa.overlays.contains(eu)) mapa.overlays.add(eu)
            eu.runOnFirstFix {
                // cidade sem nenhum ponto: vai pro tecnico SO se ele estiver dentro da
                // cidade aberta (M0.12: antes ia pro GPS e saia da cidade)
                val area = Municipios.achar(ctx, cidade.nome, cidade.uf)?.area
                if (itens.orEmpty().none { it.lat != null }) mapa.post {
                    eu.myLocation?.let { p ->
                        if (area == null || dentroDaArea(area, p.latitude, p.longitude))
                            mapa.controller.animateTo(p, 17.0, 800L)
                    }
                }
            }
        }
    }
    LaunchedEffect(recarregar, EstadoOffline.rodada, EstadoOffline.pendentes.size) {
        erro = ""
        // M1.5: o que esta preso num poste fica na coordenada dele
        try { itens = Postes.resolver(Repo.diagramas(cidade.id)) } catch (e: ErroServidor) { erro = tratar(e) }
        tracados = try { Repo.tracados(cidade.id) } catch (e: ErroServidor) { emptyList() }
    }

    // pinos: refaz quando muda a lista ou o escolhido
    /** Os ícones que ficam perto do marcador tocado na tela. */
    fun vizinhos(item: ItemDiagrama): List<ItemDiagrama> {
        val proj = mapa.projection
        val raio = 42 * ctx.resources.displayMetrics.density
        val a = proj.toPixels(GeoPoint(item.lat!!, item.lon!!), null)
        return itens.orEmpty().filter { it.lat != null && it.lon != null && it.poste.isEmpty() && it.juntoDe.isEmpty() }.filter {
            val b = proj.toPixels(GeoPoint(it.lat!!, it.lon!!), null)
            val dx = (a.x - b.x).toFloat(); val dy = (a.y - b.y).toFloat()
            dx * dx + dy * dy <= raio * raio
        }.sortedWith(compareBy({ it.id != item.id }, { it.tipo }, { it.titulo }))
    }

    // M1.6: as camadas do mapa sao reaproveitadas: as linhas so se refazem quando mudam
    // tracados/cabos, e os pinos sao atualizados um a um (so o que mudou ganha icone novo;
    // o bitmap vem do cache de Tipos.marcador) - antes tudo era recriado a cada toque
    val linhas = remember { mutableListOf<Polyline>() }
    val pinos = remember { HashMap<String, Pair<Marker, String>>() }    // id -> pino, chave do icone
    val ordemPinos = remember { mutableListOf<Marker>() }
    val pinoNovo = remember { arrayOfNulls<Marker>(1) }
    fun montarCamadas() {
        mapa.overlays.removeAll { it is Marker || it is Polyline }
        mapa.overlays.addAll(linhas)                   // por baixo dos pinos
        mapa.overlays.addAll(ordemPinos)
        pinoNovo[0]?.let { mapa.overlays.add(it) }
        mapa.invalidate()
    }

    LaunchedEffect(itens, caboEscolhido, tracados, tracadoEscolhido) {
        linhas.clear()
        // M0.38: tracados do KML por baixo de tudo
        for (tr in tracados) linhas.add(Polyline(mapa).apply {
            setPoints(tr.pontos.map { GeoPoint(it.first, it.second) })
            outlinePaint.color = try { android.graphics.Color.parseColor(tr.cor.ifEmpty { Kml.COR_TRACADO }) }
                                 catch (e: IllegalArgumentException) { 0xFFE2702A.toInt() }
            outlinePaint.strokeWidth = if (tracadoEscolhido?.id == tr.id) 12f else 6f
            setOnClickListener { _, _, _ ->
                // M0.39: tocar no tracado abre o cartao (com "Alterar traçado")
                escolhido = null; grupo = emptyList(); pontoNovo = null; caboEscolhido = null
                tracadoEscolhido = tr
                true
            }
        })
        // cabos entre locais: uma linha por cabo (os dois lados guardam a rota)
        val feitos = HashSet<String>()
        for (it0 in itens.orEmpty()) for (cabo in it0.cabos) {
            val chave = listOf(it0.id + "|" + cabo.id, cabo.destino + "|" + cabo.enlace.optString("cabo")).sorted().joinToString()
            if (!feitos.add(chave)) continue
            val pts = Enlaces.rota(cabo.enlace)
            if (pts.size < 2) continue
            val escolhidoAgora = caboEscolhido?.let { (o, c) -> o.id == it0.id && c.id == cabo.id } == true
            linhas.add(Polyline(mapa).apply {
                setPoints(pts.map { GeoPoint(it.first, it.second) })
                outlinePaint.color = if (escolhidoAgora) 0xFFF2B84B.toInt() else COR_CABO
                outlinePaint.strokeWidth = if (escolhidoAgora) 12f else 8f
                setOnClickListener { _, _, _ ->
                    escolhido = null; grupo = emptyList(); pontoNovo = null
                    caboEscolhido = it0 to cabo
                    true
                }
            })
        }
        montarCamadas()
    }

    LaunchedEffect(itens, escolhido, pontoNovo, Tema.sol) {
        val pontos = mutableListOf<GeoPoint>()
        tracados.forEach { tr -> tr.pontos.forEach { pontos += GeoPoint(it.first, it.second) } }
        val vistos = HashSet<String>()
        ordemPinos.clear()
        // M1.5: o que esta preso num poste nao ganha pino - o do poste mostra quantos tem
        itens.orEmpty().filter { it.lat != null && it.lon != null && it.poste.isEmpty() && it.juntoDe.isEmpty() }
            .sortedBy { it.id == escolhido?.id || it.noLugar.contains(escolhido?.id) }
            .forEach { item ->
                val lat = item.lat!!; val lon = item.lon!!
                pontos += GeoPoint(lat, lon)
                vistos += item.id
                val marcado = item.id == escolhido?.id || escolhido?.poste == item.id || escolhido?.juntoDe == item.id
                val chaveIcone = "${item.tipo}|$marcado|${item.noLugar.size}|${Tema.sol}"
                val antes = pinos[item.id]
                val m = antes?.first ?: Marker(mapa).apply { setAnchor(Marker.ANCHOR_CENTER, Marker.ANCHOR_CENTER) }
                if (antes == null || m.position.latitude != lat || m.position.longitude != lon) m.position = GeoPoint(lat, lon)
                if (antes?.second != chaveIcone)
                    m.icon = BitmapDrawable(ctx.resources, Tipos.marcador(ctx, item.tipo, marcado, item.noLugar.size))
                m.title = item.titulo
                m.setOnMarkerClickListener { _, _ ->
                    pontoNovo = null; caboEscolhido = null; tracadoEscolhido = null
                    val perto = vizinhos(item)
                    // M1.5: poste com equipamentos abre direto o cartao dele (com a lista)
                    if (item.tipo == "POSTE" && item.noLugar.isNotEmpty()) { grupo = emptyList(); escolhido = item }
                    else if (perto.size > 1) { grupo = perto; escolhido = null }
                    else { grupo = emptyList(); escolhido = item }
                    true
                }
                pinos[item.id] = m to chaveIcone
                ordemPinos += m
            }
        pinos.keys.retainAll(vistos)
        pinoNovo[0] = pontoNovo?.let { p ->
            Marker(mapa).apply {
                position = p
                setAnchor(Marker.ANCHOR_CENTER, Marker.ANCHOR_CENTER)
                icon = BitmapDrawable(ctx.resources, Tipos.marcador(ctx, "", true))
                setOnMarkerClickListener { _, _ -> true }
            }
        }
        montarCamadas()
        if (!enquadrado && itens != null) {
            enquadrado = true
            mapa.post {
                when {
                    pontos.size > 1 -> mapa.zoomToBoundingBox(
                        BoundingBox.fromGeoPoints(pontos).increaseByScale(1.4f), false, 60)
                    pontos.size == 1 -> { mapa.controller.setZoom(17.0); mapa.controller.setCenter(pontos[0]) }
                    else -> Municipios.achar(ctx, cidade.nome, cidade.uf)?.let { irParaArea(mapa, it.area) }
                }
            }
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
            mapa.post { mapa.controller.animateTo(GeoPoint(novo.lat, novo.lon), maxOf(mapa.zoomLevelDouble, 17.0), 600L) }
        }
    }

    // M0.13: caiu ou voltou a rede -> troca entre o mapa online e o baixado
    LaunchedEffect(MapaOffline.comRede, Tema.sol) { MapaOffline.aplicar(mapa, ctx, fonte) }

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
        MapaOffline.aplicar(mapa, ctx, fonte)
    }

    /** M1.5: so a leitura de agora (ate 5 s). Sem leitura recente: null, nunca uma posicao velha. */
    fun leituraAgora(): Location? = if (permitido) eu.lastFix?.takeIf { it.idadeMs() <= GPS_VALIDO_MS } else null
    fun minhaPosicao(): GeoPoint? = leituraAgora()?.let { GeoPoint(it.latitude, it.longitude) }

    val escolherKml = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) escopo.launch {
            try { kmlLido = ImportarKml.lerArquivo(ctx, uri) }
            catch (e: Kml.ErroKml) { toast(e.message ?: "Arquivo inválido.") }
            catch (e: Exception) { toast("Não consegui ler o arquivo: ${e.message}") }
        }
    }

    val semLocal = itens.orEmpty().filter { it.lat == null }

    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        topBar = { Column {
            TopAppBar(
                navigationIcon = { IconButton(onClick = aoVoltar) { Icon(Icons.AutoMirrored.Outlined.ArrowBack, "Voltar") } },
                title = {
                    Column {
                        Text(cidade.titulo, fontSize = 19.sp, maxLines = 1,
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
                    // Modo Sol: tema claro pra ler na rua, no sol forte
                    val ctxTema = LocalContext.current
                    IconButton(onClick = { Tema.alternar(ctxTema) }) {
                        Icon(if (Tema.sol) Icons.Outlined.DarkMode else Icons.Outlined.LightMode,
                             if (Tema.sol) "Tema escuro" else "Tema Prancheta (claro)")
                    }
                    IconButton(onClick = { trocarFonte() }) {
                        Icon(if (fonte == "mapa") Icons.Outlined.Satellite else Icons.Outlined.Map,
                             if (fonte == "mapa") "Satélite" else "Mapa")
                    }
                    Box {
                        IconButton(onClick = { menuAberto = true }) { Icon(Icons.Outlined.MoreVert, "Mais") }
                        DropdownMenu(expanded = menuAberto, onDismissRequest = { menuAberto = false }) {
                            DropdownMenuItem(text = { Text("Atualizar") },
                                             leadingIcon = { Icon(Icons.Outlined.Refresh, null) },
                                             onClick = { menuAberto = false; enquadrado = false; recarregar++ })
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
                            mapa.controller.animateTo(GeoPoint(la, lo), maxOf(mapa.zoomLevelDouble, 17.0), 600L)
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
                SmallFloatingActionButton(onClick = {
                    val p = minhaPosicao()
                    if (p != null) mapa.controller.animateTo(p, maxOf(mapa.zoomLevelDouble, 17.0), 600L)
                    else if (!permitido) explicarGps = true
                    else aviso = "Procurando o GPS... (ligue a localização do celular)"
                }) { Icon(Icons.Outlined.MyLocation, "Minha posição") }
                ExtendedFloatingActionButton(
                    // M1.5: com GPS permitido, o cadastro abre lendo o GPS na hora (com ou sem internet);
                    // sem permissao continua sendo o centro do mapa
                    onClick = { aoEquipamento(null, if (permitido) null else mapa.mapCenter as GeoPoint) },
                    icon = { Icon(Icons.Outlined.Add, null) },
                    text = { Text("Local aqui") })
            }
        },
    ) { pad ->
        Box(Modifier.fillMaxSize().padding(pad)) {
            AndroidView(factory = { mapa }, modifier = Modifier.fillMaxSize())
            Column(Modifier.align(Alignment.TopStart).padding(10.dp)) {
                if (semLocal.isNotEmpty()) {
                    AssistChip(onClick = { semLocalAberto = true },
                               label = { Text("${semLocal.size} sem localização") },
                               colors = AssistChipDefaults.assistChipColors(
                                   containerColor = MaterialTheme.colorScheme.surface,
                                   labelColor = MaterialTheme.colorScheme.onSurface),
                               leadingIcon = { Icon(Icons.Outlined.WrongLocation, null,
                                                    tint = Color(0xFFD9A441)) })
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
            Text(if (fonte == "satelite" && !MapaOffline.usandoBaixado(ctx))
                     "Imagens © Esri, Maxar" else "© OpenStreetMap",
                 fontSize = 9.sp, color = Color(0xFF202020),
                 modifier = Modifier.align(Alignment.BottomStart).padding(4.dp))
            if (escolhido == null && grupo.isNotEmpty()) {
                Card(Modifier.align(Alignment.BottomCenter).padding(10.dp).fillMaxWidth(),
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
                Card(Modifier.align(Alignment.BottomCenter).padding(10.dp).fillMaxWidth(),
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
                Card(Modifier.align(Alignment.BottomCenter).padding(10.dp).fillMaxWidth(),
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
                Card(Modifier.align(Alignment.BottomCenter).padding(10.dp).fillMaxWidth(),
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
                CartaoEquipamento(item, Modifier.align(Alignment.BottomCenter).padding(10.dp),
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
                                                    modifier = Modifier.fillMaxWidth().padding(top = 10.dp))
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
    // M0.16: etiqueta so com texto; a cor do tipo fica no icone e no pino do mapa
    if (tipo.isNotEmpty()) Box(Modifier.padding(end = 8.dp)) {
        androidx.compose.material3.Surface(color = Color.Transparent, shape = RoundedCornerShape(4.dp),
            border = androidx.compose.foundation.BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant)) {
            Text(tipo, color = MaterialTheme.colorScheme.onSurfaceVariant, fontSize = 10.sp,
                 letterSpacing = 0.6.sp, fontWeight = androidx.compose.ui.text.font.FontWeight.SemiBold,
                 modifier = Modifier.padding(horizontal = 6.dp, vertical = 1.dp))
        }
    }
}

@Composable
private fun CartaoEquipamento(item: ItemDiagrama, modifier: Modifier,
                              aoDetalhes: () -> Unit, aoCorrigir: () -> Unit, aoFusoes: () -> Unit,
                              aoObservacao: () -> Unit = {}, fotos: @Composable () -> Unit = {},
                              todos: List<ItemDiagrama> = emptyList(), aoEscolher: (ItemDiagrama) -> Unit = {},
                              aoNovoNoPoste: () -> Unit = {}, aoPrender: () -> Unit = {},
                              aoExcluir: () -> Unit = {}) {
    Card(modifier = modifier.fillMaxWidth(),
         colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
        Column(Modifier.padding(16.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                IconeTipo(item.tipo, 26)
                Spacer(Modifier.width(10.dp))
                Selo(if (item.semDiagrama) Tipos.rotulo(item.tipo).uppercase() else item.tipo)
                Text(item.titulo, fontSize = 18.sp, modifier = Modifier.weight(1f))
                IconButton(onClick = aoExcluir) {
                    Icon(Icons.Outlined.Delete, "Excluir", tint = MaterialTheme.colorScheme.error)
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
                Text("${item.equipamentos} equipamento${if (item.equipamentos == 1) "" else "s"}  ·  ${item.fusoes} fusões" +
                     (if (item.alteradoPor.isNotEmpty()) "  ·  por ${item.alteradoPor}" else ""),
                     fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
            // M0.37: observacao (toque pra escrever / editar)
            androidx.compose.material3.Surface(onClick = aoObservacao, shape = RoundedCornerShape(8.dp),
                color = MaterialTheme.colorScheme.surfaceVariant,
                modifier = Modifier.fillMaxWidth().padding(top = 10.dp)) {
                Column(Modifier.padding(horizontal = 12.dp, vertical = 8.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text("Observação", fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant,
                             modifier = Modifier.weight(1f))
                        Icon(Icons.Outlined.Edit, "Editar observação", Modifier.size(16.dp),
                             tint = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                    Text(item.observacao.ifEmpty { "Toque para escrever" }, fontSize = 14.sp, maxLines = 4,
                         overflow = androidx.compose.ui.text.style.TextOverflow.Ellipsis,
                         color = if (item.observacao.isEmpty()) MaterialTheme.colorScheme.onSurfaceVariant
                                 else MaterialTheme.colorScheme.onSurface)
                    if (item.observacaoEm == "aguardando envio")
                        Text("aguardando envio", fontSize = 11.sp, color = MaterialTheme.colorScheme.tertiary)
                }
            }
            fotos()
            Spacer(Modifier.height(12.dp))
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
                Spacer(Modifier.height(8.dp))
                Button(onClick = aoFusoes, modifier = Modifier.fillMaxWidth()) { Text("Diagrama de fusão") }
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
