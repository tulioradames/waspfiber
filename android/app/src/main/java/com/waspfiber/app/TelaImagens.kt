package com.waspfiber.app

import android.content.Context
import android.graphics.Bitmap
import android.net.Uri
import android.provider.OpenableColumns
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.rememberTransformableState
import androidx.compose.foundation.gestures.transformable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.AddPhotoAlternate
import androidx.compose.material.icons.outlined.Close
import androidx.compose.material.icons.outlined.Delete
import androidx.compose.material.icons.outlined.Image
import androidx.compose.material.icons.outlined.PhotoCamera
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties

/** M0.35: as fotos do equipamento, no alto da tela das portas */
@Composable
fun CartaoImagens(imagens: List<InfoImagem>, preparando: Int, aoCamera: () -> Unit,
                  aoGaleria: () -> Unit, aoVer: (InfoImagem) -> Unit) {
    Surface(color = MaterialTheme.colorScheme.surfaceVariant, shape = RoundedCornerShape(12.dp),
            modifier = Modifier.fillMaxWidth().padding(start = 12.dp, end = 12.dp, top = 10.dp, bottom = 2.dp)) {
        Column(Modifier.padding(start = 14.dp, end = 4.dp, top = 4.dp, bottom = 12.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Icon(Icons.Outlined.Image, null, tint = MaterialTheme.colorScheme.primary, modifier = Modifier.size(20.dp))
                Spacer(Modifier.width(10.dp))
                Text(if (imagens.isEmpty()) "Imagens" else "Imagens (${imagens.size})", fontSize = 15.sp,
                     fontWeight = FontWeight.Medium, color = MaterialTheme.colorScheme.onSurface,
                     modifier = Modifier.weight(1f))
                IconButton(onClick = aoCamera) {
                    Icon(Icons.Outlined.PhotoCamera, "Tirar foto", tint = MaterialTheme.colorScheme.primary)
                }
                IconButton(onClick = aoGaleria) {
                    Icon(Icons.Outlined.AddPhotoAlternate, "Escolher da galeria", tint = MaterialTheme.colorScheme.primary)
                }
            }
            if (imagens.isEmpty() && preparando == 0) {
                Text("Fotos da caixa, da etiqueta ou do local: toque na câmera ou na galeria.",
                     fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant,
                     modifier = Modifier.padding(end = 10.dp))
            } else {
                LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp),
                        contentPadding = PaddingValues(top = 4.dp, end = 10.dp)) {
                    items(imagens, key = { it.id }) { img ->
                        Miniatura(img, Modifier.size(84.dp).clip(RoundedCornerShape(8.dp)).clickable { aoVer(img) })
                    }
                    if (preparando > 0) item {
                        Box(Modifier.size(84.dp).clip(RoundedCornerShape(8.dp))
                                .background(MaterialTheme.colorScheme.surface), contentAlignment = Alignment.Center) {
                            CircularProgressIndicator(Modifier.size(24.dp), strokeWidth = 2.dp)
                        }
                    }
                }
            }
        }
    }
}

@Composable
fun Miniatura(img: InfoImagem, modifier: Modifier) {
    val bmp by produceState<Bitmap?>(null, img.id) {
        value = try { Imagens.bitmap(img.mini.ifEmpty { img.id }, 256) } catch (e: Exception) { null }
    }
    Box(modifier.background(MaterialTheme.colorScheme.surface), contentAlignment = Alignment.Center) {
        val b = bmp
        if (b != null) Image(b.asImageBitmap(), img.nome, contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize())
        else Icon(Icons.Outlined.Image, null, tint = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

/** a foto na tela toda, com zoom de pinça; lixeira remove do equipamento */
@Composable
fun VerImagem(img: InfoImagem, aoFechar: () -> Unit, aoRemover: () -> Unit) {
    var confirmar by remember { mutableStateOf(false) }
    var estado by remember(img.id) { mutableIntStateOf(0) }       // 0 baixando, 1 ok, 2 falhou
    val bmp by produceState<Bitmap?>(null, img.id) {
        value = try { Imagens.bitmap(img.id, 2048) } catch (e: Exception) { null }
        estado = if (value != null) 1 else 2
    }
    var escala by remember { mutableFloatStateOf(1f) }
    var desloc by remember { mutableStateOf(Offset.Zero) }
    val gesto = rememberTransformableState { zoom, pan, _ ->
        escala = (escala * zoom).coerceIn(1f, 6f)
        desloc = if (escala <= 1f) Offset.Zero else desloc + pan
    }
    Dialog(onDismissRequest = aoFechar, properties = DialogProperties(usePlatformDefaultWidth = false)) {
        Box(Modifier.fillMaxSize().background(Color.Black)) {
            val b = bmp
            when {
                b != null -> Image(b.asImageBitmap(), img.nome, contentScale = ContentScale.Fit,
                                   modifier = Modifier.fillMaxSize().transformable(gesto).graphicsLayer(
                                       scaleX = escala, scaleY = escala, translationX = desloc.x, translationY = desloc.y))
                estado == 2 -> Text("Não deu para baixar a imagem. Confira a internet.", color = Color.White,
                                    modifier = Modifier.align(Alignment.Center).padding(24.dp))
                else -> CircularProgressIndicator(Modifier.align(Alignment.Center), color = Color.White)
            }
            Row(Modifier.fillMaxWidth().background(Color.Black.copy(alpha = 0.55f)).statusBarsPadding().padding(4.dp),
                verticalAlignment = Alignment.CenterVertically) {
                IconButton(onClick = aoFechar) { Icon(Icons.Outlined.Close, "Fechar", tint = Color.White) }
                Column(Modifier.weight(1f)) {
                    Text(img.nome.ifEmpty { "Imagem" }, color = Color.White, fontSize = 15.sp, maxLines = 1,
                         overflow = TextOverflow.Ellipsis)
                    val detalhe = listOf(img.quando.take(16), img.por).filter { it.isNotEmpty() }.joinToString("  ·  ")
                    if (detalhe.isNotEmpty()) Text(detalhe, color = Color.White.copy(alpha = 0.7f), fontSize = 12.sp)
                }
                IconButton(onClick = { confirmar = true }) { Icon(Icons.Outlined.Delete, "Remover imagem", tint = Color.White) }
            }
        }
        if (confirmar) AlertDialog(onDismissRequest = { confirmar = false },
            title = { Text("Remover a imagem?") },
            text = { Text("Ela sai deste equipamento. Dá para desfazer logo depois.") },
            confirmButton = { TextButton(onClick = { confirmar = false; aoRemover() }) {
                Text("Remover", color = MaterialTheme.colorScheme.error) } },
            dismissButton = { TextButton(onClick = { confirmar = false }) { Text("Cancelar") } })
    }
}

/** nome do arquivo escolhido na galeria ("IMG_2031.jpg"), ou um nome com a data */
fun nomeDoArquivo(ctx: Context, uri: Uri, padrao: String): String = try {
    ctx.contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { c ->
        if (c.moveToFirst()) c.getString(0) else null
    }?.takeUnless { it.isBlank() || it.substringBeforeLast('.').all(Char::isDigit) }  // o seletor de fotos so da "1000000025.jpg"
        ?: padrao
} catch (e: Exception) { padrao }
