const api = '/admin/updates/api'
const find = id => document.getElementById(id)
const errors = find('error')
let csrf = ''
let working = false
let rendered = ''

const labels = {
  UPLOADED:'Đã nhận gói', VERIFIED:'Đã xác minh chữ ký và hash',
  PREPARING:'Đang chuẩn bị', READY:'Sẵn sàng cập nhật', WAITING_SAFE:'Đang chờ trạm an toàn',
  SWITCHING:'Đang chuyển release', STARTING:'Đang khởi động', CHECKING:'Đang kiểm tra',
  SUCCEEDED:'Hoàn tất', REJECTED:'Gói bị từ chối', FAILED:'Thất bại',
  ROLLING_BACK:'Đang quay lại', ROLLED_BACK:'Đã quay lại', RECOVERY_REQUIRED:'Cần phục hồi thủ công',
}

async function request(path, body, contentType) {
  const options = body ? {method:'POST',body,headers:{'X-CSRF-Token':csrf,'Content-Type':contentType}} : {}
  const response = await fetch(api + path, options)
  if (response.status === 401) throw new Error('Phiên đã hết hạn. Mở trang Quản trị để đăng nhập lại.')
  if (!response.ok) {
    const error = await response.json().catch(() => ({}))
    throw new Error(error.detail || 'Không thể đọc trạng thái updater')
  }
  return response.json()
}

function element(tag, text) {
  const node = document.createElement(tag)
  node.textContent = text
  return node
}

async function change(action, body = '{}', type = 'application/json') {
  if (working) return
  working = true
  errors.textContent = 'Đang gửi…'
  try {
    await request(action, body, type)
    errors.textContent = ''
  } catch (error) {
    errors.textContent = error.message
  } finally {
    working = false
    await refresh()
  }
}

function showJob(job) {
  const row = element('article','')
  row.append(element('strong', (job.release?.version || job.id) + ' · ' + (labels[job.state] || job.state)))
  if (job.message) row.append(element('p',job.message))
  if (job.release || job.detail) {
    const details = element('details','')
    details.append(element('summary','Chi tiết kỹ thuật'))
    if (job.release) {
      const r = job.release
      details.append(element('p',r.release_id + ' · ' + r.built_at + '\nKhóa ' + r.key_id +
        ' · ' + r.target.architecture + ' · Python ' + r.target.python + '\n' + r.changelog))
    }
    if (job.detail) details.append(element('p',job.detail))
    row.append(details)
  }
  if (job.state === 'READY') {
    const install = element('button','Cập nhật')
    install.onclick = () => {
      if (confirm('Cập nhật khi phiên thu đã đóng và AI rảnh?')) change('/jobs/' + job.id + '/activate')
    }
    const discard = element('button','Bỏ qua gói')
    discard.onclick = () => change('/jobs/' + job.id + '/discard')
    row.append(install,discard)
  }
  return row
}

async function refresh() {
  try {
    const status = await request('/status')
    csrf = status.csrf
    find('current').textContent = status.version + ' · ' + status.current +
      (status.actual ? '' : ' · Chưa xác nhận tiến trình')
    find('station').textContent = status.reason || 'Trạm sẵn sàng cập nhật'
    find('rollback').hidden = !status.previous
    const entries = JSON.stringify(status.jobs)
    if (entries !== rendered) {
      find('jobs').replaceChildren(...status.jobs.map(showJob))
      rendered = entries
    }
  } catch (error) {
    errors.textContent = error.message
  }
}

find('upload').onsubmit = event => {
  event.preventDefault()
  const file = find('package').files[0]
  if (file) change('/upload',file,'application/zip')
}
find('rollback').onclick = () => {
  if (confirm('Khởi động lại bản ổn định trước đó khi trạm đã đóng?')) change('/rollback')
}
await refresh()
setInterval(refresh,2000)
