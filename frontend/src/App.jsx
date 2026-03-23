import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom'
import Navbar from './components/Navbar.jsx'
import ChatPage from './pages/ChatPage.jsx'
import MemoryGraphPage from './pages/MemoryGraphPage.jsx'

export default function App() {
  return (
    <BrowserRouter>
      <Navbar />
      <Routes>
        <Route path="/" element={<Navigate to="/chat" replace />} />
        <Route path="/chat" element={<ChatPage />} />
        <Route path="/memory" element={<MemoryGraphPage />} />
      </Routes>
    </BrowserRouter>
  )
}
