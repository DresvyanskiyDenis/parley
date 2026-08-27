import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import { userEvent } from '@testing-library/user-event';
import { EnumSelect } from '../EnumSelect';

describe('EnumSelect', () => {
  const mockOptions = [
    { value: 'option1', label: 'Option 1' },
    { value: 'option2', label: 'Option 2' },
    { value: 'option3', label: 'Option 3' },
  ];

  it('should render a select element with all options', () => {
    render(
      <EnumSelect
        value="option1"
        options={mockOptions}
        onChange={vi.fn()}
      />
    );

    const select = screen.getByRole('combobox');
    expect(select).toBeInTheDocument();
    expect(screen.getByText('Option 1')).toBeInTheDocument();
    expect(screen.getByText('Option 2')).toBeInTheDocument();
    expect(screen.getByText('Option 3')).toBeInTheDocument();
  });

  it('should display the selected value', () => {
    render(
      <EnumSelect
        value="option2"
        options={mockOptions}
        onChange={vi.fn()}
      />
    );

    const select = screen.getByRole('combobox') as HTMLSelectElement;
    expect(select.value).toBe('option2');
  });

  it('should call onChange when a different option is selected', async () => {
    const mockOnChange = vi.fn();
    const user = userEvent.setup();

    render(
      <EnumSelect
        value="option1"
        options={mockOptions}
        onChange={mockOnChange}
      />
    );

    const select = screen.getByRole('combobox');
    await user.selectOptions(select, 'option3');

    expect(mockOnChange).toHaveBeenCalledWith('option3');
  });

  it('should be disabled when disabled prop is true', () => {
    render(
      <EnumSelect
        value="option1"
        options={mockOptions}
        onChange={vi.fn()}
        disabled={true}
      />
    );

    const select = screen.getByRole('combobox') as HTMLSelectElement;
    expect(select.disabled).toBe(true);
  });

  it('should not be disabled when disabled prop is false or undefined', () => {
    const { rerender } = render(
      <EnumSelect
        value="option1"
        options={mockOptions}
        onChange={vi.fn()}
        disabled={false}
      />
    );

    let select = screen.getByRole('combobox') as HTMLSelectElement;
    expect(select.disabled).toBe(false);

    rerender(
      <EnumSelect
        value="option1"
        options={mockOptions}
        onChange={vi.fn()}
      />
    );

    select = screen.getByRole('combobox') as HTMLSelectElement;
    expect(select.disabled).toBe(false);
  });

  it('should render with enum-select class', () => {
    render(
      <EnumSelect
        value="option1"
        options={mockOptions}
        onChange={vi.fn()}
      />
    );

    const select = screen.getByRole('combobox');
    expect(select).toHaveClass('enum-select');
  });
});
