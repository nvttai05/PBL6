import { render, screen } from '@testing-library/react'
import { describe, it, expect } from 'vitest'
import { Trace } from './components'

describe('Raw sensor display', () => {
  it('shows actual supplied readings', () => {
    render(<Trace channel={{ key: 'test', label: 'TGS2602', source: 'A0', unit: 'V', value: 1.25, color: '#167866', values: [1.2, 1.25, 1.3] }} />)
    expect(screen.getByRole('img', { name: /Biểu đồ TGS2602/ })).toBeInTheDocument()
    expect(screen.getByText('1,25')).toBeInTheDocument()
  })
  it('preserves null gaps and never draws zero for an error', () => {
    const { container } = render(<Trace channel={{ key:'gap',label:'MQ3',source:'A1',unit:'V',value:null,color:'#167866',values:[1.2,null,NaN,1.3] }} />)
    expect(screen.getByText('—')).toBeInTheDocument()
    const path=container.querySelector('svg path:last-child')?.getAttribute('d')
    expect(path?.match(/M/g)).toHaveLength(2)
    expect(path).not.toContain('NaN')
  })
  it('handles an empty initial channel', () => {
    const { container } = render(<Trace channel={{key:'empty',label:'BME688',source:'I2C',unit:'kΩ',value:null,color:'#123',values:[]}} />)
    expect(container.innerHTML).not.toContain('NaN')
  })
})
