import { useState } from 'react';
import { fireEvent, render, screen } from '@testing-library/react';
import { Keypad } from './keypad';

function Host({ capture }: { capture: boolean }) {
  const [v, setV] = useState('');
  return (<><button>UPI</button><input aria-label="note" /><span data-testid="v">{v}</span>
    <Keypad value={v} onChange={setV} allowDecimal captureTyping={capture} /></>);
}

describe('Keypad captureTyping', () => {
  it('takes typed digits from anywhere (e.g. right after clicking a method button)', () => {
    render(<Host capture />);
    const upi = screen.getByText('UPI'); upi.focus();
    fireEvent.keyDown(upi, { key: '1' }); fireEvent.keyDown(upi, { key: '2' }); fireEvent.keyDown(upi, { key: '.' }); fireEvent.keyDown(upi, { key: '5' });
    expect(screen.getByTestId('v').textContent).toBe('12.5');
    fireEvent.keyDown(upi, { key: 'Backspace' });
    expect(screen.getByTestId('v').textContent).toBe('12.');
  });
  it('does not steal keys typed in a text field, and counts a key once when the pad has focus', () => {
    render(<Host capture />);
    fireEvent.keyDown(screen.getByLabelText('note'), { key: '7' });
    expect(screen.getByTestId('v').textContent).toBe('');
    fireEvent.keyDown(screen.getByText('9'), { key: '9' });
    expect(screen.getByTestId('v').textContent).toBe('9');
  });
  it('is off by default', () => {
    render(<Host capture={false} />);
    fireEvent.keyDown(screen.getByText('UPI'), { key: '4' });
    expect(screen.getByTestId('v').textContent).toBe('');
  });
});
