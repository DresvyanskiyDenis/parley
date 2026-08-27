import { ReactNode } from 'react';

interface Props {
  label: string;
  help?: string;
  children: ReactNode;
}

export function SettingsField({ label, help, children }: Props) {
  return (
    <div className="settings-field">
      <label className="settings-field__label">{label}</label>
      <div className="settings-field__control">
        {children}
        {help && <p className="settings-field__help">{help}</p>}
      </div>
    </div>
  );
}
