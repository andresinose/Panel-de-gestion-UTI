import React from 'react'
import { describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import ConfirmarInforme from './ConfirmarInforme.jsx'

const c = {
  type: 'confirm_report', id: 'sol_1',
  alcance: { carrera: 'MEDICINA', sede: null, periodos: ['B25', 'A26'] },
  dirigido_a: { nombre: 'Ana Solicitante', cargo: 'Decana' },
  asunto: 'Informe de la planta docente · Medicina · B25, A26',
  conclusiones: ['Conclusión uno.', 'Conclusión dos.'], recomendaciones: ['Recomendación uno.'],
  opciones: { carrera: ['DERECHO', 'MEDICINA'], sede: ['MATRIZ', 'QUITO'], periodo: ['B25', 'A26'] },
}

describe('ConfirmarInforme', () => {
  it('muestra la propuesta con sus valores por defecto', () => {
    render(<ConfirmarInforme c={c} onConfirm={() => {}} onCancel={() => {}} />)
    expect(screen.getByLabelText('Dirigido a · nombre').value).toBe('Ana Solicitante')
    expect(screen.getByLabelText('Dirigido a · cargo').value).toBe('Decana')
    expect(screen.getByLabelText('Asunto').value).toBe(c.asunto)
    expect(screen.getByLabelText('Conclusiones').value).toBe('Conclusión uno.\nConclusión dos.')
    expect(screen.getByLabelText('Carrera').value).toBe('MEDICINA')
  })

  it('sin cambios confirma con un objeto vacío', () => {
    const onConfirm = vi.fn()
    render(<ConfirmarInforme c={c} onConfirm={onConfirm} onCancel={() => {}} />)
    fireEvent.click(screen.getByRole('button', { name: /generar informe/i }))
    expect(onConfirm).toHaveBeenCalledWith({})
  })

  it('envía solo los campos modificados', () => {
    const onConfirm = vi.fn()
    render(<ConfirmarInforme c={c} onConfirm={onConfirm} onCancel={() => {}} />)
    fireEvent.change(screen.getByLabelText('Dirigido a · nombre'), { target: { value: 'Rector Prueba' } })
    fireEvent.change(screen.getByLabelText('Carrera'), { target: { value: 'DERECHO' } })
    fireEvent.change(screen.getByLabelText('Recomendaciones'), { target: { value: 'Nueva recomendación.\n\n' } })
    fireEvent.click(screen.getByRole('button', { name: /generar informe/i }))
    expect(onConfirm).toHaveBeenCalledWith({
      dirigido_a: { nombre: 'Rector Prueba', cargo: 'Decana' }, carrera: 'DERECHO', recomendaciones: ['Nueva recomendación.'],
    })
  })

  it('permite cancelar y bloquea los botones mientras trabaja', () => {
    const onCancel = vi.fn()
    const { rerender } = render(<ConfirmarInforme c={c} onConfirm={() => {}} onCancel={onCancel} />)
    fireEvent.click(screen.getByRole('button', { name: /cancelar/i }))
    expect(onCancel).toHaveBeenCalled()
    rerender(<ConfirmarInforme c={c} onConfirm={() => {}} onCancel={onCancel} busy />)
    expect(screen.getByRole('button', { name: /generando/i }).disabled).toBe(true)
  })
})
