import React from 'react'
import { describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import EntrevistaDocumento from './EntrevistaDocumento.jsx'

const e = {
  type: 'interview', id: 'ent_1', tipos: ['docx', 'pptx'],
  sugerido: { proposito: 'comite', audiencia: 'directivos', estilo: 'ejecutivo', balance: 'equilibrado', extension: 'estandar',
    contenido: ['dedicacion', 'categoria'], proposito_libre: '' },
  opciones: {
    proposito: { seguimiento: 'Seguimiento interno', comite: 'Comité o consejo', otro: 'Otro' },
    audiencia: { directivos: 'Rectorado o directivos', externos: 'Evaluadores externos' },
    estilo: { ejecutivo: 'Ejecutivo', tecnico: 'Técnico', academico: 'Académico' },
    balance: { visual: 'Más visual', equilibrado: 'Equilibrado', narrativo: 'Más narrativo' },
    extension: { breve: 'Breve', estandar: 'Estándar', detallado: 'Detallado' },
    contenido: { dedicacion: 'Dedicación', categoria: 'Categoría', sede: 'Sede' },
  },
}

describe('EntrevistaDocumento', () => {
  it('muestra las opciones sugeridas ya marcadas', () => {
    render(<EntrevistaDocumento e={e} onResponder={() => {}} />)
    expect(screen.getByLabelText('Propósito').value).toBe('comite')
    expect(screen.getByRole('radio', { name: 'Ejecutivo' }).checked).toBe(true)
    expect(screen.getByRole('checkbox', { name: 'Dedicación' }).checked).toBe(true)
    expect(screen.getByRole('checkbox', { name: 'Sede' }).checked).toBe(false)
    expect(screen.queryByLabelText('Describa el propósito')).toBeNull()
  })

  it('envía el perfil con los cambios del usuario', () => {
    const onResponder = vi.fn()
    render(<EntrevistaDocumento e={e} onResponder={onResponder} />)
    fireEvent.click(screen.getByRole('radio', { name: 'Técnico' }))
    fireEvent.click(screen.getByRole('radio', { name: 'Breve' }))
    fireEvent.click(screen.getByRole('checkbox', { name: 'Sede' }))
    fireEvent.click(screen.getByRole('button', { name: /continuar/i }))
    expect(onResponder).toHaveBeenCalledWith({ ...e.sugerido, estilo: 'tecnico', extension: 'breve', contenido: ['dedicacion', 'categoria', 'sede'] })
  })

  it('propósito «otro» pide una descripción y sin contenido no deja continuar', () => {
    render(<EntrevistaDocumento e={e} onResponder={() => {}} />)
    fireEvent.change(screen.getByLabelText('Propósito'), { target: { value: 'otro' } })
    expect(screen.getByLabelText('Describa el propósito').maxLength).toBe(160)
    fireEvent.click(screen.getByRole('checkbox', { name: 'Dedicación' }))
    fireEvent.click(screen.getByRole('checkbox', { name: 'Categoría' }))
    expect(screen.getByRole('button', { name: /continuar/i }).disabled).toBe(true)
  })

  it('extensión solo aparece si hay presentación y el botón se bloquea al trabajar', () => {
    const { rerender } = render(<EntrevistaDocumento e={{ ...e, tipos: ['docx'] }} onResponder={() => {}} />)
    expect(screen.getByText(/extensión/i)).toBeTruthy()  // el informe también tiene extensión
    rerender(<EntrevistaDocumento e={e} onResponder={() => {}} busy />)
    expect(screen.getByRole('button', { name: /preparando/i }).disabled).toBe(true)
  })
})
