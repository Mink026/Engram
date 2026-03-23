import { NavLink } from 'react-router-dom'

const styles = {
  nav: {
    display: 'flex',
    alignItems: 'center',
    padding: '0 20px',
    height: '52px',
    background: 'var(--surface)',
    borderBottom: '1px solid var(--border)',
    flexShrink: 0,
    gap: '8px',
  },
  brand: {
    fontWeight: 700,
    fontSize: '16px',
    color: 'var(--accent)',
    letterSpacing: '0.02em',
    marginRight: '20px',
    textDecoration: 'none',
  },
  link: {
    padding: '6px 14px',
    borderRadius: '8px',
    textDecoration: 'none',
    fontSize: '14px',
    fontWeight: 500,
    color: 'var(--text-muted)',
    transition: 'all 0.15s',
  },
  activeLink: {
    background: 'var(--surface2)',
    color: 'var(--text)',
  },
}

export default function Navbar() {
  return (
    <nav style={styles.nav}>
      <span style={styles.brand}>engram</span>
      <NavLink
        to="/chat"
        style={({ isActive }) => ({ ...styles.link, ...(isActive ? styles.activeLink : {}) })}
      >
        对话
      </NavLink>
      <NavLink
        to="/memory"
        style={({ isActive }) => ({ ...styles.link, ...(isActive ? styles.activeLink : {}) })}
      >
        记忆图谱
      </NavLink>
    </nav>
  )
}
