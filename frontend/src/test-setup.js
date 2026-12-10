// Limpia el DOM entre pruebas (Testing Library no lo hace solo sin `globals: true`).
import { afterEach } from 'vitest'
import { cleanup } from '@testing-library/react'

afterEach(cleanup)
