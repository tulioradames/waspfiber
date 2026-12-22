package com.waspfiber.app

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

// W1.0: as pecas da versao web (web/css/app.css e inicio.css) em Compose, pra todas as
// telas do app terem o mesmo desenho: campo com o rotulo em cima, botao de 6dp de
// canto, cartao branco com borda fina, chip de filtro, abas em pilula, barra do topo.

/** Campo como o da web: rotulo pequeno em cima, caixa clara com borda fina. */
@Composable
fun CampoWeb(valor: String, aoMudar: (String) -> Unit, rotulo: String, modifier: Modifier = Modifier,
             dica: String = "", ajuda: String = "", sufixo: (@Composable () -> Unit)? = null,
             icone: ImageVector? = null, linhas: Int = 1, somenteLeitura: Boolean = false,
             final: (@Composable () -> Unit)? = null,
             teclado: KeyboardOptions = KeyboardOptions.Default, acoes: KeyboardActions = KeyboardActions.Default,
             visual: VisualTransformation = VisualTransformation.None, habilitado: Boolean = true) {
    val c = MaterialTheme.colorScheme
    Column(modifier) {
        if (rotulo.isNotEmpty()) Text(rotulo, style = MaterialTheme.typography.labelMedium.copy(
            fontSize = 13.sp, fontWeight = FontWeight.SemiBold), color = c.onSurface,
            modifier = Modifier.padding(bottom = 6.dp))
        OutlinedTextField(
            value = valor, onValueChange = aoMudar, singleLine = linhas == 1, minLines = linhas,
            readOnly = somenteLeitura, enabled = habilitado,
            placeholder = if (dica.isNotEmpty()) ({ Text(dica, color = c.onSurfaceVariant.copy(alpha = .75f)) }) else null,
            suffix = sufixo, leadingIcon = icone?.let { { Icon(it, null, Modifier.size(18.dp), tint = c.onSurfaceVariant) } },
            trailingIcon = final, keyboardOptions = teclado, keyboardActions = acoes, visualTransformation = visual,
            shape = MaterialTheme.shapes.extraSmall, textStyle = MaterialTheme.typography.bodyLarge.copy(fontSize = 15.sp),
            colors = OutlinedTextFieldDefaults.colors(
                unfocusedContainerColor = c.surfaceContainerLow, focusedContainerColor = c.surface,
                disabledContainerColor = c.surfaceContainerLow,
                unfocusedBorderColor = c.outlineVariant, focusedBorderColor = c.primary,
                disabledBorderColor = c.outlineVariant),
            modifier = Modifier.fillMaxWidth(),
        )
        if (ajuda.isNotEmpty()) Text(ajuda, style = MaterialTheme.typography.bodySmall, color = c.onSurfaceVariant,
                                     modifier = Modifier.padding(top = 4.dp))
    }
}

/** Botao principal da web (.bt.primario): verde cheio, canto 6dp. */
@Composable
fun BotaoPrimario(texto: String, aoTocar: () -> Unit, modifier: Modifier = Modifier, icone: ImageVector? = null,
                  habilitado: Boolean = true, perigo: Boolean = false, conteudo: (@Composable RowScope.() -> Unit)? = null) {
    val c = MaterialTheme.colorScheme
    Button(onClick = aoTocar, enabled = habilitado, modifier = modifier.heightIn(min = 44.dp),
           shape = MaterialTheme.shapes.extraSmall,
           colors = ButtonDefaults.buttonColors(containerColor = if (perigo) c.error else c.primary,
                                                contentColor = c.onPrimary),
           contentPadding = PaddingValues(horizontal = 16.dp, vertical = 8.dp)) {
        if (conteudo != null) conteudo() else {
            if (icone != null) { Icon(icone, null, Modifier.size(18.dp)); Spacer(Modifier.width(8.dp)) }
            Text(texto, fontWeight = FontWeight.SemiBold, fontSize = 15.sp)
        }
    }
}

/** Botao secundario da web (.bt): branco com borda. */
@Composable
fun BotaoSecundario(texto: String, aoTocar: () -> Unit, modifier: Modifier = Modifier, icone: ImageVector? = null,
                    habilitado: Boolean = true, perigo: Boolean = false) {
    val c = MaterialTheme.colorScheme
    OutlinedButton(onClick = aoTocar, enabled = habilitado, modifier = modifier.heightIn(min = 44.dp),
                   shape = MaterialTheme.shapes.extraSmall, border = BorderStroke(1.dp, c.outline),
                   colors = ButtonDefaults.outlinedButtonColors(containerColor = c.surface,
                                                                contentColor = if (perigo) c.error else c.onSurface),
                   contentPadding = PaddingValues(horizontal = 14.dp, vertical = 8.dp)) {
        if (icone != null) { Icon(icone, null, Modifier.size(18.dp)); Spacer(Modifier.width(8.dp)) }
        Text(texto, fontSize = 15.sp)
    }
}

/** Cartao da web: branco, borda fina, canto 8dp. */
@Composable
fun CartaoWeb(modifier: Modifier = Modifier, aoTocar: (() -> Unit)? = null, selecionado: Boolean = false,
              conteudo: @Composable () -> Unit) {
    val c = MaterialTheme.colorScheme
    Surface(modifier = modifier.fillMaxWidth().then(if (aoTocar != null) Modifier.clip(MaterialTheme.shapes.small)
                .clickable(onClick = aoTocar) else Modifier),
            shape = MaterialTheme.shapes.small, color = if (selecionado) c.primaryContainer else c.surface,
            border = BorderStroke(1.dp, if (selecionado) c.primary.copy(alpha = .45f) else c.outlineVariant)) {
        conteudo()
    }
}

/** Quadradinho do icone (como o .icone-cidade da web): fundo verde claro, icone verde. */
@Composable
fun BlocoIcone(icone: ImageVector, cor: Color? = null, tamanho: Int = 38) {
    val c = MaterialTheme.colorScheme
    Box(Modifier.size(tamanho.dp).background(if (cor != null) cor else c.primaryContainer, MaterialTheme.shapes.small),
        contentAlignment = Alignment.Center) {
        Icon(icone, null, Modifier.size((tamanho * 0.5f).dp), tint = if (cor != null) Color.White else c.primary)
    }
}

/** Chip de filtro da web (.chip): pilula com bolinha da cor do tipo e a contagem. */
@Composable
fun ChipWeb(texto: String, ligado: Boolean, aoTocar: () -> Unit, cor: Color? = null, contagem: Int? = null) {
    val c = MaterialTheme.colorScheme
    Row(Modifier.clip(RoundedCornerShape(50)).background(if (ligado) c.primaryContainer else c.surface)
            .border(1.dp, if (ligado) c.primary.copy(alpha = .55f) else c.outlineVariant, RoundedCornerShape(50))
            .clickable(onClick = aoTocar).padding(horizontal = 11.dp, vertical = 6.dp),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        if (cor != null) Box(Modifier.size(8.dp).background(cor, RoundedCornerShape(2.dp)))
        Text(texto, fontSize = 13.sp, color = if (ligado) c.onPrimaryContainer else c.onSurface,
             fontWeight = if (ligado) FontWeight.SemiBold else FontWeight.Normal)
        if (contagem != null) Text(contagem.toString(), fontSize = 12.sp, color = c.onSurfaceVariant)
    }
}

/** Abas em pilula da web (Cidades | Backbone): caixa branca com a aba escolhida verde clara. */
@Composable
fun AbasWeb(abas: List<Triple<String, ImageVector, Int?>>, escolhida: Int, aoEscolher: (Int) -> Unit,
            modifier: Modifier = Modifier) {
    val c = MaterialTheme.colorScheme
    Row(modifier.background(c.surface, MaterialTheme.shapes.small)
            .border(1.dp, c.outlineVariant, MaterialTheme.shapes.small).padding(3.dp),
        horizontalArrangement = Arrangement.spacedBy(2.dp)) {
        abas.forEachIndexed { i, (texto, icone, n) ->
            val sel = i == escolhida
            Row(Modifier.clip(MaterialTheme.shapes.extraSmall).background(if (sel) c.primaryContainer else Color.Transparent)
                    .clickable { aoEscolher(i) }.padding(horizontal = 12.dp, vertical = 8.dp),
                verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(7.dp)) {
                Icon(icone, null, Modifier.size(16.dp), tint = if (sel) c.primary else c.onSurfaceVariant)
                Text(texto, fontSize = 14.sp, fontWeight = FontWeight.SemiBold,
                     color = if (sel) c.onPrimaryContainer else c.onSurfaceVariant)
                if (n != null) Text(n.toString(), fontSize = 12.sp, color = c.onSurfaceVariant)
            }
        }
    }
}

/** Caixa de busca da web (.caixa-busca): lupa, texto e o x pra limpar. */
@Composable
fun BuscaWeb(valor: String, aoMudar: (String) -> Unit, dica: String, modifier: Modifier = Modifier) {
    val c = MaterialTheme.colorScheme
    Row(modifier.heightIn(min = 42.dp).background(c.surface, MaterialTheme.shapes.extraSmall)
            .border(1.dp, c.outline, MaterialTheme.shapes.extraSmall).padding(horizontal = 11.dp),
        verticalAlignment = Alignment.CenterVertically) {
        Icon(IconesWasp.search, null, Modifier.size(17.dp), tint = c.onSurfaceVariant)
        Spacer(Modifier.width(9.dp))
        Box(Modifier.weight(1f).padding(vertical = 10.dp)) {
            if (valor.isEmpty()) Text(dica, color = c.onSurfaceVariant, fontSize = 15.sp, maxLines = 1,
                                      overflow = TextOverflow.Ellipsis)
            BasicTextField(valor, aoMudar, singleLine = true, cursorBrush = SolidColor(c.primary),
                           textStyle = MaterialTheme.typography.bodyLarge.copy(fontSize = 15.sp, color = c.onSurface),
                           modifier = Modifier.fillMaxWidth())
        }
        if (valor.isNotEmpty()) IconButton(onClick = { aoMudar("") }, modifier = Modifier.size(32.dp)) {
            Icon(IconesWasp.x, "Limpar", Modifier.size(16.dp), tint = c.onSurfaceVariant)
        }
    }
}

/** Barra do topo da web (.topo): branca, linha fina embaixo; voltar, titulo e acoes. */
@Composable
fun TopoWeb(titulo: @Composable () -> Unit, aoVoltar: (() -> Unit)? = null,
            acoes: @Composable RowScope.() -> Unit = {}) {
    val c = MaterialTheme.colorScheme
    Column(Modifier.background(c.surface).statusBarsPadding()) {
        Row(Modifier.fillMaxWidth().height(56.dp).padding(start = if (aoVoltar != null) 4.dp else 16.dp, end = 4.dp),
            verticalAlignment = Alignment.CenterVertically) {
            if (aoVoltar != null) IconButton(onClick = aoVoltar) {
                Icon(IconesWasp.arrowLeft, "Voltar", Modifier.size(20.dp), tint = c.onSurface)
            }
            Box(Modifier.weight(1f)) { titulo() }
            acoes()
        }
        HorizontalDivider(color = c.outlineVariant)
    }
}

/** Botao so com icone, do jeito da web (.bi): icone 20dp na cor do texto. */
@Composable
fun BotaoIconeWeb(icone: ImageVector, descricao: String, aoTocar: () -> Unit, cor: Color? = null,
                  habilitado: Boolean = true) {
    IconButton(onClick = aoTocar, enabled = habilitado) {
        Icon(icone, descricao, Modifier.size(20.dp), tint = cor ?: MaterialTheme.colorScheme.onSurface)
    }
}

/** Selo pequeno do tipo (POP, CEO...) como o .selo da web. */
@Composable
fun SeloWeb(texto: String, cor: Color) {
    Text(texto, fontSize = 10.5.sp, fontWeight = FontWeight.Bold, color = cor, letterSpacing = .4.sp,
         modifier = Modifier.background(cor.copy(alpha = .12f), RoundedCornerShape(4.dp))
             .padding(horizontal = 6.dp, vertical = 2.dp))
}

/** Rodape da web (.status): linha fina em cima, texto pequeno e o credito. */
@Composable
fun RodapeWeb(texto: String = "") {
    val c = MaterialTheme.colorScheme
    Column(Modifier.fillMaxWidth().background(c.surface).navigationBarsPadding()) {
        HorizontalDivider(color = c.outlineVariant)
        Column(Modifier.padding(horizontal = 16.dp, vertical = 8.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            if (texto.isNotEmpty()) Text(texto, fontSize = 12.sp, color = c.onSurfaceVariant, maxLines = 1,
                                         overflow = TextOverflow.Ellipsis)
            Creditos()
        }
    }
}

/** A barra do topo das telas internas, no desenho da web: branca, titulo 17sp
 *  semi-negrito, icones de 20dp e a linha fina embaixo (no lugar do TopAppBar puro). */
@androidx.compose.material3.ExperimentalMaterial3Api
@Composable
fun BarraTopoWeb(title: @Composable () -> Unit, modifier: Modifier = Modifier,
                 navigationIcon: @Composable () -> Unit = {}, actions: @Composable RowScope.() -> Unit = {},
                 @Suppress("UNUSED_PARAMETER") colors: androidx.compose.material3.TopAppBarColors? = null) {
    val c = MaterialTheme.colorScheme
    Column(modifier) {
        androidx.compose.material3.TopAppBar(
            title = {
                androidx.compose.material3.ProvideTextStyle(MaterialTheme.typography.titleMedium.copy(
                    fontSize = 17.sp, fontWeight = FontWeight.SemiBold)) { title() }
            },
            navigationIcon = navigationIcon, actions = actions,
            colors = androidx.compose.material3.TopAppBarDefaults.topAppBarColors(
                containerColor = c.surface, navigationIconContentColor = c.onSurface,
                actionIconContentColor = c.onSurface),
            expandedHeight = 56.dp,
        )
        HorizontalDivider(color = c.outlineVariant)
    }
}
