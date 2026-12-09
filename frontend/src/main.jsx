import React from 'react'
import { createRoot } from 'react-dom/client'
import '@fontsource-variable/plus-jakarta-sans'
import App from './App.jsx'
import './styles.css'

// Red de seguridad: ante un error de la interfaz se muestra un aviso con salida, nunca una pantalla en blanco.
class Limite extends React.Component {
  state = { error: null }
  static getDerivedStateFromError(error) { return { error } }
  render() {
    if (!this.state.error) return this.props.children
    return (
      <div style={{ minHeight: '100vh', display: 'grid', placeItems: 'center', fontFamily: 'var(--font)', padding: 24 }}>
        <div className="card" style={{ maxWidth: 460, textAlign: 'center', display: 'grid', gap: 12 }}>
          <h4 style={{ justifyContent: 'center' }}>Algo salió mal en la pantalla</h4>
          <p style={{ margin: 0 }}>Su información no se perdió. Recargue la página para continuar.</p>
          <button className="btn primary" onClick={() => { localStorage.removeItem('usuario'); location.hash = ''; location.reload() }}>Recargar e ingresar de nuevo</button>
        </div></div>)
  }
}

createRoot(document.getElementById('root')).render(<Limite><App /></Limite>)
