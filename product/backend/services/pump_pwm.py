"""One PWM request per station, polled by the existing station worker."""
from dataclasses import asdict, dataclass
import json
import time
from uuid import uuid4

from robonose_s3.usb_protocol import valid_pwm

from ..update_gate import admission


@dataclass
class PwmJob:
    id: str
    actor: str
    session: str
    pct: int
    before: int
    expires: float
    state: str = 'PENDING'
    sent: bool = False
    applied: int | None = None
    error: str | None = None

    def public(self):
        return {key: getattr(self,key) for key in ('id','pct','state','applied','error')}


class PumpPwm:
    def __init__(self,station,clock=time.monotonic):
        self.station=station
        self.clock=clock
        self.jobs={}
        self.session=None
        self.latest=None
        self.start=None

    def _maintenance(self):
        root=self.station.settings.update_root
        return root and (root/'maintenance').exists()

    @staticmethod
    def _sample(s, floor=0):
        scan=s.get('pwm_scan')
        return (s.get('pwm_scan_fresh') and scan and scan['seq']>floor
                and scan['boot_id']==s['device_info']['boot_id']
                and scan['phase']=='MONITOR'
                and all(scan[key]==s[key] for key in ('session_id','context_epoch','pwm_revision','pump_pwm_pct')))

    def reason(self,s):
        if self.station.settings.mode!='hardware':
            return 'Chỉ điều khiển PWM trong phiên phần cứng'
        if not s or self.station.state=='OFFLINE' or self.station.closing:
            return 'Mở phiên thiết bị trước'
        bounds=s.get('pwm_profile')
        if not bounds:
            return 'Firmware chưa hỗ trợ điều chỉnh PWM'
        approved=self.station.settings.pump_pwm_bounds
        if not approved or tuple(approved)!=bounds or bounds[0]==bounds[1]:
            return 'Dải PWM chưa được duyệt hoặc chưa khớp với ESP32'
        if self._maintenance():
            return 'Trạm đang bảo trì'
        if self.station.active_id or self.station.state!='READY' or s['phase']!='MONITOR':
            return 'Chỉ điều chỉnh ở MONITOR khi trạm đang rảnh'
        if not (s.get('heartbeat_healthy') and s.get('pwm_heartbeat') and self._sample(s)):
            return 'Đang chờ heartbeat và tín hiệu cảm biến'
        if self.latest and self.latest.state=='PENDING':
            return 'Đang chờ ESP32 xác nhận'
        return None

    def status(self,s):
        bounds=s.get('pwm_profile') if s else None
        return {'bounds':bounds,'reason':self.reason(s),
                'applied_pct':s['pump_pwm_pct'] if bounds and s.get('heartbeat_healthy') else None,
                'job':self.latest.public() if self.latest else None}

    def submit(self,actor,key,pct):
        s=self.station.gateway.snapshot()
        session=s.get('session_id') if s else None
        if session!=self.session:
            self.jobs.clear()
            self.latest=None
            self.session=session
        job=self.jobs.get((actor,key))
        if job:
            if job.pct!=pct:
                raise ValueError('Khóa yêu cầu PWM đã dùng cho mức khác')
            return job.public()
        reason=self.reason(s)
        if reason:
            raise ValueError(reason)
        if not valid_pwm(pct,s['pwm_profile']):
            raise ValueError('PWM ngoài dải hoặc sai bước đã xác nhận')
        if len(self.jobs)>=1024:
            raise ValueError('Phiên đã đạt giới hạn yêu cầu PWM')
        job=PwmJob(str(uuid4()),actor,session,pct,s['pump_pwm_pct'],self.clock()+5)
        self.station.log(json.dumps({'id':job.id,'session':session,'phase':'MONITOR','before':job.before,
                                      'pct':pct},ensure_ascii=False),'ADMIN_PUMP_PWM_REQUESTED',actor)
        self.jobs[(actor,key)]=self.latest=job
        return job.public()

    def _finish(self,job,*,error=None,applied=None):
        job.error,job.applied=error,applied
        job.state='FAILED' if error else 'APPLIED'
        audit=asdict(job)
        del audit['expires'],audit['sent']
        self.station.log(json.dumps({**audit,'phase':'MONITOR'},ensure_ascii=False),'ADMIN_PUMP_PWM',job.actor)

    def cancel(self):
        self.start=None
        if self.latest and self.latest.state=='PENDING':
            self._finish(self.latest,error='Phiên thiết bị đang đóng hoặc lỗi')

    def _post(self,pct,identifier):
        try:
            with admission(self.station.settings.update_root):
                return self.station.gateway.post_pwm(pct,identifier)
        except BlockingIOError:
            return False

    def tick(self,s):
        job=self.latest
        if not job or job.state!='PENDING':
            return
        if (not s or s.get('session_id')!=job.session or self.station.closing or self._maintenance()
                or s['phase']!='MONITOR' or self.clock()>=job.expires):
            self._finish(job,error='Phiên thay đổi hoặc hết hạn xác nhận PWM')
            if job.sent and s and s.get('session_id')==job.session:
                self.station.gateway.session.request_stop('PWM state unconfirmed')
            return
        if not job.sent:
            if self.station.active_id:
                self._finish(job,error='Trạm đã giữ chỗ cho lượt mới')
            elif tuple(self.station.settings.pump_pwm_bounds or ())!=s.get('pwm_profile'):
                self._finish(job,error='Dải PWM không khớp cấu hình đã duyệt')
            elif not (s.get('heartbeat_healthy') and s.get('pwm_heartbeat') and self._sample(s)):
                self._finish(job,error='Tín hiệu hoặc heartbeat không còn hợp lệ')
            elif self._post(job.pct,job.id):
                job.sent=True
            else:
                self._finish(job,error='Không thể gửi yêu cầu PWM')
            return
        reply=s.get('pwm_reply')
        if reply and reply['host_id']==job.id:
            if reply['accepted']:
                same_context=reply['session_id']==job.session and reply['context_epoch']==s['context_epoch']
                # The serial owner can complete the pending request just before
                # the station receives the corresponding projected context.
                if same_context and reply['pwm_revision']>s['pwm_revision']:
                    return
                if same_context and reply['pwm_revision']==s['pwm_revision'] and s['pump_pwm_pct']==job.pct:
                    self._finish(job,applied=reply['pump_pwm_pct'])
                else:
                    self._finish(job,error='ACK PWM cũ hoặc sai ngữ cảnh')
                    self.station.gateway.session.request_stop('PWM context mismatch')
            else:
                self._finish(job,error='ESP32 từ chối: '+reply['reason'])

    def before_start(self,s,measurement_id):
        if (not s or s['phase']!='MONITOR' or self._maintenance()
                or self.station.gateway.session.stop_requested.is_set()):
            raise RuntimeError('Phiên không còn sẵn sàng để bắt đầu')
        if not s.get('pwm_profile'):
            return True  # Legacy firmware contract permits only 80% while active.
        if not self.start or self.start['measurement']!=measurement_id:
            self.start={'measurement':measurement_id,'session':s['session_id'],
                        'id':str(uuid4()),'floor':s['sample_count'],'expires':self.clock()+8,'sent':False}
        start=self.start
        if start['session']!=s['session_id'] or self.clock()>=start['expires']:
            raise RuntimeError('Không xác nhận được PWM 80% trước START')
        if self.latest and self.latest.state=='PENDING':
            return False
        if not (s.get('heartbeat_healthy') and s.get('pwm_heartbeat')):
            return False
        if not start['sent'] and s['pump_pwm_pct']!=80:
            if not self._sample(s):
                return False
            if not self._post(80,start['id']):
                raise RuntimeError('Không thể gửi yêu cầu về PWM 80%')
            start['sent']=True
            return False
        if start['sent']:
            reply=s.get('pwm_reply')
            if not reply or reply['host_id']!=start['id']:
                return False
            if (not reply['accepted'] or reply['session_id']!=start['session']
                    or reply['context_epoch']!=s['context_epoch'] or reply['pwm_revision']<s['pwm_revision']):
                raise RuntimeError('ESP32 chưa xác nhận PWM 80%')
            if reply['pwm_revision']>s['pwm_revision']:
                return False
            start['floor']=max(start['floor'],reply['barrier_seq'])
        if s['pump_pwm_pct']==80 and self._sample(s,start['floor']):
            self.start=None
            return True
        return False
