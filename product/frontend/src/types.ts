export type User = { id: string; username: string; display_name: string; role: 'USER' | 'ADMIN'; status: string; created_at: number }
export type SessionControls = { open: boolean; close: boolean }
export type Auth = { user: User; csrf_token: string }
export type Channel = { key: string; label: string; source: string; unit: string; value: number | null; color: string; values: (number | null)[] }
export type Device = { mode: string; synthetic: boolean; station_status: string; phase: string | null; hardware_connected: boolean; capturing: boolean; timestamp: number; channels: Channel[]; message: string; pump_pwm_pct: number; valve_energized: boolean; air_path_commanded: string; remaining_s: number | null; instruction?: string; active_measurement_id: string | null; session_controls?: SessionControls; quality: { overall?: string; reasons?: string[]; signals?: Record<string, { status: string }> }; heartbeat_healthy?: boolean; off_confirmed?: boolean; device_info?: Record<string, unknown>; writer?: Record<string, unknown>; messages?: string[]; config?: Record<string, number> }
export type Dashboard = { display_name: string; samples: number; measurements: number; reference_samples: number; ai_status: Record<string, unknown>; recent_measurements: { id: string; name: string; status: string }[] }
export type AdminDashboard = { accounts: number; active_sessions: number; samples: number; station_status: string; stage: number; ai_status: Record<string, unknown> }
export type AuditLog = { id: string; action: string; message: string; created_at: number; actor_id: string | null }
