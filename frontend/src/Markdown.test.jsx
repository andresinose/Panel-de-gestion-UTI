import React from 'react'
import { describe, expect, it } from 'vitest'
import { render } from '@testing-library/react'
import Markdown from './Markdown.jsx'

describe('Markdown', () => {
  it('muestra negritas y viñetas', () => {
    const { container } = render(<Markdown texto={'La mayor es **MEDICINA**.\n- **MEDICINA**: 206\n- **DERECHO**: 167'} />)
    expect(container.querySelectorAll('strong')).toHaveLength(3)
    expect(container.querySelectorAll('ul li')).toHaveLength(2)
  })
  it('no interpreta HTML del modelo (seguridad)', () => {
    const { container } = render(<Markdown texto={'<img src=x onerror=alert(1)> hola'} />)
    expect(container.querySelector('img')).toBeNull()
    expect(container.textContent).toContain('<img')
  })
})
