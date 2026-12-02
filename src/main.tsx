import React from 'react'
import ReactDOM from 'react-dom/client'
import App from './App'
import WorkspaceBoundary from './components/WorkspaceBoundary'
import './index.css'

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <WorkspaceBoundary><App /></WorkspaceBoundary>
  </React.StrictMode>,
)
