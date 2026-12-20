import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { expect, test, vi } from 'vitest'
import { api } from './api'
import { ModelAdmin } from './model-admin'

vi.mock('./api', () => ({ api: vi.fn() }))

test('shows only the two identity defaults and the fixed V6A coffee model', async () => {
  const mock = vi.mocked(api)
  mock.mockImplementation(async (path,method) => path==='/admin/j3' ? {owners:[],owner:'',people:[],session_open:false,available:false,approved:{},approved_current:false} : method==='POST' ?
    { IDENTIFICATION:{default:'f2'}, COFFEE:{default:'v6a'} } : {
      policy:{IDENTIFICATION:{default:'gallery'},COFFEE:{default:'v6a'}},
      models:[
        {key:'gallery',task:'IDENTIFICATION',label:'Gallery Z+BME',status:'READY'},
        {key:'f2',task:'IDENTIFICATION',label:'DSRM F2',status:'READY'},
        {key:'v6a',task:'COFFEE',label:'V6A',status:'READY'},
      ],
    })
  render(<ModelAdmin />)
  const field=await screen.findByLabelText('Phương pháp mặc định')
  expect(within(field).getAllByRole('option').map(option=>option.textContent)).toEqual(['Gallery Z+BME','DSRM F2'])
  expect(screen.getByText('V6A · Sẵn sàng')).toBeInTheDocument()
  expect(screen.queryByText(/Profile Match-Session/)).not.toBeInTheDocument()
  fireEvent.change(field,{target:{value:'f2'}})
  fireEvent.click(screen.getByRole('button',{name:'Lưu cấu hình'}))
  await waitFor(()=>expect(mock).toHaveBeenCalledWith('/admin/model-policy','POST',{task:'IDENTIFICATION',default:'f2'}))
  expect(await screen.findByText('Đã lưu phương pháp mặc định.')).toBeInTheDocument()
})
