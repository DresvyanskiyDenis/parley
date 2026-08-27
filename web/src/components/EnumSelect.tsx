interface EnumSelectOption {
  value: string;
  label: string;
}

interface EnumSelectProps {
  value: string;
  options: EnumSelectOption[];
  onChange: (value: string) => void;
  disabled?: boolean;
  id?: string;
  'aria-label'?: string;
}

export function EnumSelect({
  value,
  options,
  onChange,
  disabled = false,
  id,
  'aria-label': ariaLabel
}: EnumSelectProps) {
  return (
    <select
      id={id}
      className="enum-select"
      value={value}
      onChange={(e) => onChange(e.target.value)}
      disabled={disabled}
      aria-label={ariaLabel}
    >
      {options.map((opt) => (
        <option key={opt.value} value={opt.value}>
          {opt.label}
        </option>
      ))}
    </select>
  );
}
