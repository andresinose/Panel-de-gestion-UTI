import { describe, expect, it } from 'vitest'
import { filtrosDe, limpiarTexto, parseTexto } from './lib.js'

describe('parseTexto', () => {
  it('separa cuerpo, fuente y nota', () => {
    const r = parseTexto('Hay 641 docentes.\n\nFuente: a26.xlsx · datos v1\nNota: aviso')
    expect(r).toEqual({ cuerpo: 'Hay 641 docentes.', fuente: 'a26.xlsx · datos v1', nota: 'aviso' })
  })
})

describe('limpiarTexto', () => {
  it('quita decimales innecesarios y usa coma decimal con espacio antes de %', () => {
    expect(limpiarTexto('B25 tiene 256.0 y una variación del 11.3%.')).toBe('B25 tiene 256 y una variación del 11,3 %.')
  })
  it('elimina la frase de filtros (se muestran como chips)', () => {
    expect(limpiarTexto('Hay 641 docentes. Filtros aplicados: periodo=A26.')).toBe('Hay 641 docentes.')
  })
  it('no toca códigos de periodo ni años', () => {
    expect(limpiarTexto('En A26 (2026) hay 641.')).toBe('En A26 (2026) hay 641.')
  })
  it('agrega separador de miles en cifras de 4 o más dígitos', () => {
    expect(limpiarTexto('Se asignaron 1686.4 horas y 2512 horas en total.')).toBe('Se asignaron 1.686,4 horas y 2.512 horas en total.')
  })
})

describe('filtrosDe', () => {
  it('convierte la línea de fuente en chips con etiquetas en español', () => {
    expect(filtrosDe('a26.xlsx · filtros: dedicacion=TIEMPO COMPLETO/TIEMPO PARCIAL; sede=QUITO · datos v1')).toEqual([
      { k: 'Dedicación', v: 'TIEMPO COMPLETO · TIEMPO PARCIAL' }, { k: 'Sede', v: 'QUITO' }])
  })
  it('devuelve vacío sin filtros', () => { expect(filtrosDe('a26.xlsx · filtros: sin filtros')).toEqual([]) })
})
