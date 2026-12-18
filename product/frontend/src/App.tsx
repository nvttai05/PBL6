import { ModelAdmin } from "./model-admin"
import { createContext, useCallback, useContext, useEffect, useState } from 'react'
import type { FormEvent, ReactNode } from 'react'
import { BrowserRouter, Link, NavLink, Navigate, Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import { useList, ListToolbar, ListState, Pagination } from './lists'
import { useSearchParams } from 'react-router-dom'
import { api, ApiError, setCsrf } from './api'
import { Empty, Glyph, Mark } from './components'
import type { AuditLog, Auth, User } from './types'
import { Backups, Help, Library, MeasurementPage, MeasurementTracker, ModeBanner, People } from './workflows'

import { Capture } from './simple-workflows'

import { AdminDashboardView, DevicePage, MonitoringPage, ScentFingerprint, UserDashboard } from './experience'

type AuthContext = { auth: Auth | null; setAuth: (a: Auth | null) => void }
const Context = createContext<AuthContext>({ auth: null, setAuth: () => undefined })
const useAuth = () => useContext(Context)

function AuthPage({ register = false }: { register?: boolean }) {
  const { auth, setAuth } = useAuth(), navigate = useNavigate()
  const [error, setError] = useState(''), [success, setSuccess] = useState(''), [pending, setPending] = useState(false)
  if (auth) return <Navigate to={auth.user.role === 'ADMIN' ? '/admin' : '/app'} replace />
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setError(''); setSuccess(''); setPending(true)
    const form = new FormData(event.currentTarget)
    const body = { username: form.get('username'), password: form.get('password'), ...(register ? { display_name: form.get('display_name') } : {}) }
    try {
      if (register) {
        await api('/auth/register', 'POST', body)
        navigate('/login?registered=1')
      } else {
        const result = await api<Auth>('/auth/login', 'POST', body)
        setAuth(result); navigate(result.user.role === 'ADMIN' ? '/admin' : '/app')
      }
    } catch (e) { setError((e as Error).message) } finally { setPending(false) }
  }
  return <div className="auth-page">
    <section className="auth-story"><Link className="brand" to="/login"><Mark /><span>RoboNose<span className="brand-sub">AI + IoT / ELECTRONIC NOSE</span></span></Link>
      <span className="eyebrow">INTELLIGENT ODOR SENSING</span><h1>Nhận diện mùi.<br /><em>Kết nối dữ liệu.<br />Ứng dụng AI.</em></h1>
      <p>Nền tảng mũi điện tử: thu tín hiệu từ năm cảm biến, quản lý mẫu mùi và kết nối mô hình nhận diện.</p>
      <ScentFingerprint /><div className="auth-capabilities"><span><Glyph kind="fingerprint" />Danh tính mùi</span><span><Glyph kind="chip" />Mảng cảm biến</span><span><Glyph kind="wave" />IoT Monitoring</span></div>
      <div className="story-foot">ROBONOSE / PBL6<span>AI-powered Electronic Nose System</span></div>
    </section>
    <section className="auth-form"><div className="auth-form-inner"><span className="badge amber">ROBONOSE PRODUCT</span><h2>{register ? 'Tạo tài khoản' : 'Chào mừng trở lại'}</h2><p>{register ? 'Bắt đầu với tài khoản cá nhân của bạn.' : 'Đăng nhập vào hệ thống nhận diện và giám sát mùi.'}</p>
      {!register && new URLSearchParams(window.location.search).has('registered') && <p className="notice" role="status">Đã tạo tài khoản. Bạn có thể đăng nhập.</p>}
      <form onSubmit={submit}>
        {register && <label>Tên hiển thị<input name="display_name" autoComplete="name" maxLength={100} required placeholder="Tên của bạn" /></label>}
        <label>Tên đăng nhập<input name="username" autoComplete="username" minLength={3} maxLength={32} pattern="[a-zA-Z0-9][a-zA-Z0-9_.\-]{2,31}" required placeholder="Ví dụ: nguyenvan" /></label>
        <label>Mật khẩu<input name="password" type="password" autoComplete={register ? 'new-password' : 'current-password'} minLength={10} maxLength={128} required placeholder="Tối thiểu 10 ký tự" /></label>
        {error && <p className="error" role="alert">{error}</p>}{success && <p role="status">{success}</p>}
        <button className="button primary full" disabled={pending}>{pending ? 'Đang xử lý…' : register ? 'Tạo tài khoản' : 'Đăng nhập'}</button>
      </form><p className="auth-switch">{register ? 'Đã có tài khoản?' : 'Chưa có tài khoản?'} <Link to={register ? '/login' : '/register'}>{register ? 'Đăng nhập' : 'Đăng ký ngay'}</Link></p>
      <div className="auth-note"><Glyph kind="shield" /><span>Tài khoản quản trị được tạo riêng trên máy vận hành. Chế độ dữ liệu và trạng thái AI được ghi rõ sau khi đăng nhập.</span></div>
    </div></section>
  </div>
}

function LegacyCaptureRoute() {
  const location = useLocation(), params = new URLSearchParams(location.search)
  const route = params.get('purpose') === 'ENROLLMENT' || !params.has('purpose') ? '/app/enroll' : '/app/identify'
  if (params.get('purpose') === 'VERIFICATION') params.set('notice', 'verification-removed')
  params.delete('purpose')
  return <Navigate to={route + (params.size ? '?' + params.toString() : '')} replace />
}

function Protected({ admin = false, children }: { admin?: boolean; children: ReactNode }) {
  const { auth } = useAuth()
  if (!auth) return <Navigate to="/login" replace />
  if (admin && auth.user.role !== 'ADMIN') return <Navigate to="/app" replace />
  return <>{children}</>
}

function Layout({ admin = false }: { admin?: boolean }) {
  const { auth, setAuth } = useAuth(), location = useLocation()
  const [logoutError, setLogoutError] = useState(''), [navOpen, setNavOpen] = useState(false)
  const prefix = admin ? '/admin' : '/app'
  const links = admin ? [
    ['', 'grid', 'Tổng quan'], ['/device', 'wave', 'Thiết bị & tín hiệu'], ['/users', 'person', 'Tài khoản'], ['/persons', 'fingerprint', 'Hồ sơ danh tính'], ['/samples', 'database', 'Mẫu mùi'], ['/backups', 'shield', 'Sao lưu'], ['/models','settings','Quản lý model'], ['/logs', 'clock', 'Nhật ký'], ['/help', 'help', 'Hướng dẫn'], ['/account', 'settings', 'Tài khoản của tôi'],
  ] : [
    ['', 'grid', 'Tổng quan'], ['/enroll', 'fingerprint', 'Đăng ký mẫu mùi'], ['/identify', 'scan', 'Nhận diện danh tính'], ['/coffee', 'wave', 'Phát hiện cà phê'], ['/history', 'database', 'Thư viện mẫu'], ['/persons', 'person', 'Hồ sơ danh tính'], ['/monitor', 'wave', 'Giám sát cảm biến'], ['/help', 'help', 'Hướng dẫn'], ['/account', 'settings', 'Tài khoản của tôi'],
  ]
  function selectedPath(path: string) { const [url, query] = path.split('?'); return location.pathname === prefix + url && (!query || new URLSearchParams(location.search).get('purpose') === new URLSearchParams(query).get('purpose') || (!location.search && query.includes('ENROLLMENT'))) }
  const selected = links.find(([path]) => selectedPath(path))?.[2] || (location.pathname.includes('/measurements/') ? 'Theo dõi lượt đo' : 'RoboNose')
  useEffect(() => { setNavOpen(false) }, [location.pathname, location.search])
  useEffect(() => { const close = (e: KeyboardEvent) => { if (e.key === 'Escape') setNavOpen(false) }; window.addEventListener('keydown', close); return () => window.removeEventListener('keydown', close) }, [])
  async function logout() { try { await api('/auth/logout', 'POST', {}); setAuth(null) } catch (e) { setLogoutError((e as Error).message) } }
  return <div className={`shell ${navOpen ? 'nav-open' : ''}`}>
    <a className="skip-link" href="#main-content">Đến nội dung chính</a>
    {navOpen && <button className="nav-backdrop" aria-label="Đóng menu" onClick={() => setNavOpen(false)} />}
    <aside className="sidebar" id="primary-navigation"><Link className="brand" to={prefix}><Mark /><span>RoboNose<span className="brand-sub">ELECTRONIC NOSE SYSTEM</span></span></Link>
      <div className="nav-label">{admin ? 'OPERATIONS CENTER' : 'USER CONSOLE'}</div><nav aria-label="Điều hướng chính">{links.map(([path, icon, label]) => <NavLink className={() => selectedPath(path) ? 'active' : ''} key={path} to={prefix + path}><Glyph kind={icon} /><span>{label}</span></NavLink>)}{admin && <a href="/admin/updates/"><Glyph kind="settings" /><span>Quản lý phiên bản</span></a>}</nav>
      {auth?.user.role === 'ADMIN' && <Link className="switch-space" to={admin ? '/app' : '/admin'}><Glyph kind="shield" />{admin ? 'Mở không gian User' : 'Mở quản trị'}</Link>}
      <div className="sidebar-bottom"><div className="station-note"><Glyph kind="chip" /><div><strong>RoboNose Station</strong><small>ESP32-S3 / 5 cảm biến</small></div></div><div className="identity-line"><span className="avatar">{auth?.user.display_name.slice(0, 1).toUpperCase()}</span><div><strong>{auth?.user.display_name}</strong><small>{admin ? 'Quản trị viên' : 'Người dùng'}</small></div><button className="icon-button" onClick={logout} aria-label="Đăng xuất"><Glyph kind="logout" /></button></div>{logoutError && <p className="error" role="alert">{logoutError}</p>}</div>
    </aside>
    <div className="workspace"><header className="topbar"><button className="icon-button menu-toggle" aria-label={navOpen ? 'Đóng điều hướng' : 'Mở điều hướng'} aria-controls="primary-navigation" aria-expanded={navOpen} onClick={() => setNavOpen(!navOpen)}><Glyph kind={navOpen ? 'close' : 'menu'} /></button><div className="breadcrumb"><span>{admin ? 'Quản trị' : 'RoboNose'}</span><span className="crumb">/</span><strong>{selected}</strong></div><span className="console-label"><Glyph kind={admin ? 'settings' : 'chip'} />{admin ? 'ADMIN' : 'AI + IoT'}</span></header>
      <main className="main" id="main-content"><ModeBanner />{!location.pathname.includes('/measurements/') && <MeasurementTracker key={auth!.user.id} userId={auth!.user.id} compact />}
        <Routes><Route index element={admin ? <AdminDashboardView /> : <UserDashboard />} /><Route path="account" element={<Account />} /><Route path="help" element={<Help />} />
          <Route path="measurements/:identifier" element={<MeasurementPage userId={auth!.user.id} />} />
          {admin ? <><Route path="users" element={<Accounts />} /><Route path="persons" element={<><PageTitle title="Hồ sơ danh tính" text="Quản lý thông tin và sự đồng ý sử dụng mẫu." /><People /></>} /><Route path="samples" element={<Library admin />} /><Route path="backups" element={<Backups />} /><Route path="device" element={<DevicePage />} /><Route path="logs" element={<Logs />} /><Route path="models" element={<ModelAdmin />} /></> : <><Route path="identity" element={<LegacyCaptureRoute />} /><Route path="enroll" element={<Capture key="enroll" />} /><Route path="identify" element={<Capture key="identify" purpose="IDENTIFICATION" />} /><Route path="coffee" element={<Capture key="coffee" coffee />} /><Route path="history" element={<Library />} /><Route path="persons" element={<><PageTitle title="Hồ sơ danh tính" text="Tạo hồ sơ trước khi đăng ký mẫu mùi." /><People /></>} /><Route path="monitor" element={<MonitoringPage />} /></>}
          <Route path="*" element={<Navigate to={prefix} replace />} />
        </Routes>
      </main><footer><span>RoboNose / AI-powered Electronic Nose System</span><span>PBL6 · Một trạm, một lượt đo</span></footer>
    </div>
  </div>
}

function useLoad<T>(path: string) {
  const [data, setData] = useState<T | null>(null), [error, setError] = useState('')
  const reload = useCallback(() => { api<T>(path).then(value => { setData(value); setError('') }).catch(e => setError(e.message)) }, [path])
  useEffect(reload, [reload])
  return { data, error, reload }
}

function PageTitle({ title, text }: { title: string; text: string }) { return <div className="page-title"><div><span className="eyebrow">ROBONOSE WORKSPACE</span><h1>{title}</h1><p>{text}</p></div></div> }
function ErrorBox({ error }: { error: string }) { return error ? <p className="error" role="alert">{error}</p> : null }
function Accounts() {
  const [params] = useSearchParams()
  const list = useList<User>('/admin/users', { status: params.get('account_filter') || '' }, 'account_')
  const [error, setError] = useState(''), [pending, setPending] = useState('')
  async function toggle(u: User) { setPending(u.id); setError(''); try { await api(`/admin/users/${u.id}/status`, 'PATCH', { status: u.status === 'ACTIVE' ? 'DISABLED' : 'ACTIVE' }); list.reload() } catch (e) { setError((e as Error).message) } finally { setPending('') } }
  return <><PageTitle title="Quản lý tài khoản" text="Danh sách tài khoản trong hệ thống." /><ErrorBox error={error} /><section className="panel table-wrap"><ListToolbar label="Tìm tài khoản" value={list.term} onChange={list.setSearch}><label>Trạng thái<select value={list.filter} onChange={e => list.setFilter(e.target.value)}><option value="">Tất cả</option><option value="ACTIVE">Hoạt động</option><option value="DISABLED">Đã khóa</option></select></label></ListToolbar><ListState loading={list.loading} error={list.error} empty={!list.data?.items.length} retry={list.reload} />
    <table><thead><tr><th>Tên hiển thị</th><th>Đăng nhập</th><th>Vai trò</th><th>Trạng thái</th><th>Thao tác</th></tr></thead><tbody>{list.data?.items.map(u => <tr key={u.id}><td><strong>{u.display_name}</strong></td><td>{u.username}</td><td>{u.role}</td><td>{u.status === 'ACTIVE' ? 'Hoạt động' : 'Đã khóa'}</td><td>{u.role === 'ADMIN' ? 'Được bảo vệ' : <button className="button subtle" disabled={pending === u.id} onClick={() => toggle(u)}>{u.status === 'ACTIVE' ? 'Khóa tài khoản' : 'Mở lại'}</button>}</td></tr>)}</tbody></table><Pagination data={list.data} offset={list.offset} onChange={list.setOffset} disabled={list.loading} /></section></>
}

function Logs() {
  const list = useList<AuditLog>('/admin/logs', {}, 'log_')
  return <><PageTitle title="Nhật ký hệ thống" text="Tìm sự kiện theo nội dung hoặc loại thao tác." /><section className="panel"><ListToolbar label="Tìm sự kiện" value={list.term} onChange={list.setSearch} /><ListState loading={list.loading} error={list.error} empty={!list.data?.items.length} retry={list.reload} /><div className="audit-list">{list.data?.items.map(l => <article key={l.id}><span className="audit-icon"><Glyph kind="shield" /></span><div><strong>{l.message}</strong><small>{l.action}</small></div><time>{new Date(l.created_at * 1000).toLocaleString('vi-VN')}</time></article>)}</div><Pagination data={list.data} offset={list.offset} onChange={list.setOffset} disabled={list.loading} /></section></>
}

function Account() {
  const { auth, setAuth } = useAuth(), [message, setMessage] = useState(''), [error, setError] = useState(''), [pending, setPending] = useState(false)
  async function profile(e: FormEvent<HTMLFormElement>) { e.preventDefault(); setMessage(''); setError(''); setPending(true); try { const user = await api<User>('/auth/me', 'PATCH', { display_name: new FormData(e.currentTarget).get('display_name') }); if (auth) setAuth({ ...auth, user }); setMessage('Đã cập nhật tên hiển thị.') } catch (e) { setError((e as Error).message) } finally { setPending(false) } }
  async function password(e: FormEvent<HTMLFormElement>) { e.preventDefault(); setError(''); setPending(true); const form = new FormData(e.currentTarget); try { await api('/auth/change-password', 'POST', { current_password: form.get('current'), new_password: form.get('new') }); setAuth(null); window.location.assign('/login') } catch (e) { setError((e as Error).message) } finally { setPending(false) } }
  return <><PageTitle title="Tài khoản của tôi" text="Quản lý thông tin truy cập. Hồ sơ danh tính mùi được quản lý tại Danh tính mùi." /><ErrorBox error={error} />{message && <p className="notice" role="status">{message}</p>}<div className="account-grid"><section className="panel"><h2>Thông tin cá nhân</h2><form onSubmit={profile}><label>Tên đăng nhập<input value={auth?.user.username || ''} disabled /></label><label>Tên hiển thị<input name="display_name" defaultValue={auth?.user.display_name} required maxLength={100} /></label><button className="button primary" disabled={pending}>Lưu thông tin</button></form></section><section className="panel"><h2>Đổi mật khẩu</h2><p className="muted">Đổi mật khẩu sẽ đăng xuất mọi phiên hiện tại.</p><form onSubmit={password}><label>Mật khẩu hiện tại<input name="current" type="password" autoComplete="current-password" required /></label><label>Mật khẩu mới<input name="new" type="password" autoComplete="new-password" minLength={10} maxLength={128} required /></label><button className="button primary" disabled={pending}>Đổi mật khẩu</button></form></section></div></>
}

function Root() {
  const [auth, updateAuth] = useState<Auth | null>(null), [loading, setLoading] = useState(true), [loadError, setLoadError] = useState('')
  const setAuth = useCallback((value: Auth | null) => { updateAuth(value); setCsrf(value?.csrf_token || '') }, [])
  useEffect(() => {
    api<Auth>('/auth/me').then(setAuth).catch(e => { if (!(e instanceof ApiError && e.status === 401)) setLoadError(e.message) }).finally(() => setLoading(false))
    const expire = () => setAuth(null); window.addEventListener('session-expired', expire)
    return () => window.removeEventListener('session-expired', expire)
  }, [setAuth])
  if (loading) return <div className="loading" role="status"><Mark /><p>Đang kết nối hệ thống RoboNose…</p></div>
  if (loadError) return <div className="loading"><p role="alert">{loadError}</p><button className="button primary" onClick={() => window.location.reload()}>Thử kết nối lại</button></div>
  return <Context.Provider value={{ auth, setAuth }}><Routes><Route path="/login" element={<AuthPage />} /><Route path="/register" element={<AuthPage register />} /><Route path="/app/*" element={<Protected><Layout /></Protected>} /><Route path="/admin/*" element={<Protected admin><Layout admin /></Protected>} /><Route path="*" element={<Navigate to={auth ? auth.user.role === 'ADMIN' ? '/admin' : '/app' : '/login'} replace />} /></Routes></Context.Provider>
}

export default function App() { return <BrowserRouter><Root /></BrowserRouter> }
