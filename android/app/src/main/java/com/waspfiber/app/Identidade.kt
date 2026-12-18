package com.waspfiber.app

import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Shapes
import androidx.compose.material3.Text
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

// Mesmas superfícies, seleção e ações da Prancheta e do Grafite no Windows.
// Cores técnicas de fibras e tipos de equipamento continuam independentes.
val Cores = darkColorScheme(
    primary = Color(0xFF69D8C0), onPrimary = Color(0xFF062F29),
    primaryContainer = Color(0xFF1B3D39), onPrimaryContainer = Color(0xFF9BEAD8),
    secondary = Color(0xFF64D8A2), onSecondary = Color(0xFF002C1D),
    secondaryContainer = Color(0xFF1B3D39), onSecondaryContainer = Color(0xFFB5F7E8),
    tertiary = Color(0xFFFFCB76), onTertiary = Color(0xFF402600),
    tertiaryContainer = Color(0xFF40311B), onTertiaryContainer = Color(0xFFFFD99C),
    background = Color(0xFF0E181A), onBackground = Color(0xFFEFF6F5),
    surface = Color(0xFF192629), onSurface = Color(0xFFEFF6F5),
    surfaceVariant = Color(0xFF223337), onSurfaceVariant = Color(0xFFA7BCBB),
    surfaceContainerLowest = Color(0xFF101A1C), surfaceContainerLow = Color(0xFF141F21),
    surfaceContainer = Color(0xFF192629), surfaceContainerHigh = Color(0xFF223337),
    surfaceContainerHighest = Color(0xFF2B3B3E), surfaceTint = Color(0xFF69D8C0),
    outline = Color(0xFF718B8C), outlineVariant = Color(0xFF334649), error = Color(0xFFFF9186),
)

val CoresSol = lightColorScheme(
    primary = Color(0xFF00776B), onPrimary = Color.White,
    primaryContainer = Color(0xFFDFF3EE), onPrimaryContainer = Color(0xFF075D55),
    secondary = Color(0xFF147653), onSecondary = Color.White,
    secondaryContainer = Color(0xFFDFF3EE), onSecondaryContainer = Color(0xFF075D55),
    tertiary = Color(0xFF935610), onTertiary = Color.White,
    tertiaryContainer = Color(0xFFFFEBCD), onTertiaryContainer = Color(0xFF713F05),
    background = Color(0xFFF2F6F5), onBackground = Color(0xFF142D30),
    surface = Color.White, onSurface = Color(0xFF142D30),
    surfaceVariant = Color(0xFFEFF5F4), onSurfaceVariant = Color(0xFF52696D),
    surfaceContainerLowest = Color.White, surfaceContainerLow = Color(0xFFF7FAF9),
    surfaceContainer = Color(0xFFF2F6F5), surfaceContainerHigh = Color.White,
    surfaceContainerHighest = Color(0xFFE5EDEB), surfaceTint = Color(0xFF00776B),
    outline = Color(0xFF78918E), outlineVariant = Color(0xFFDEE7E6), error = Color(0xFFB42318),
)

val FormasWaspFiber = Shapes(
    extraSmall = RoundedCornerShape(8.dp),
    small = RoundedCornerShape(10.dp),
    medium = RoundedCornerShape(14.dp),
    large = RoundedCornerShape(18.dp),
    extraLarge = RoundedCornerShape(22.dp),
)

private fun titulo(tamanho: Int, altura: Int) = TextStyle(
    fontSize = tamanho.sp, lineHeight = altura.sp, fontWeight = FontWeight.SemiBold,
    letterSpacing = if (tamanho >= 19) (-0.4).sp else 0.sp,
)

val TipografiaWaspFiber = Typography(
    headlineMedium = titulo(26, 33),
    headlineSmall = titulo(22, 29),
    titleLarge = titulo(19, 25),
    titleMedium = titulo(16, 22),
    titleSmall = titulo(14, 20),
    bodyLarge = TextStyle(fontSize = 16.sp, lineHeight = 23.sp),
    bodyMedium = TextStyle(fontSize = 14.sp, lineHeight = 20.sp),
    bodySmall = TextStyle(fontSize = 13.sp, lineHeight = 18.sp),
    labelLarge = titulo(14, 20),
)

@Composable
fun MarcaWaspFiber(grande: Boolean = false) {
    val tinta = MaterialTheme.colorScheme.primary
    Row(horizontalArrangement = Arrangement.spacedBy(if (grande) 12.dp else 8.dp),
        verticalAlignment = Alignment.CenterVertically) {
        Image(painterResource(R.drawable.vespa), null,
              if (grande) Modifier.size(76.dp, 46.dp) else Modifier.size(50.dp, 30.dp))
        Text(buildAnnotatedString {
            append("Wasp")
            withStyle(androidx.compose.ui.text.SpanStyle(color = tinta)) { append("Fiber") }
        }, style = if (grande) MaterialTheme.typography.headlineMedium else MaterialTheme.typography.titleLarge,
           maxLines = 1, color = MaterialTheme.colorScheme.onSurface)
    }
}
