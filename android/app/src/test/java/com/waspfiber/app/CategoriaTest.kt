package com.waspfiber.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** M0.34: abas Cidades | Backbone */
class CategoriaTest {
    @Test fun servidorAntigoSemCategoriaViraCidade() {
        assertEquals(CATEGORIA_CIDADE, categoriaDe(null))
        assertEquals(CATEGORIA_CIDADE, categoriaDe(""))
        assertEquals(CATEGORIA_CIDADE, categoriaDe("qualquer"))
        assertEquals(CATEGORIA_BACKBONE, categoriaDe("backbone"))
    }

    @Test fun cidadeSabeSeEBackbone() {
        assertFalse(Cidade("c1", "Campina Grande", "PB", "Campina Grande - PB", 2).backbone)
        assertTrue(Cidade("b1", "Backbone CG-JP", "", "Backbone CG-JP", 3, CATEGORIA_BACKBONE).backbone)
    }
}
