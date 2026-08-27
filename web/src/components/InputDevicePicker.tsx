import { useCallback, useEffect, useState } from 'react';
import { ipc, type AudioInputDevice } from '../lib/ipc';
import { useSettings } from '../state/settings';

interface InputDevicePickerProps {
  // Disabled while recording so the user can't swap mid-session.
  disabled?: boolean;
}

/// Dropdown over the macOS audio input devices.
///
/// "System default" is always offered as the first option (value = "default")
/// and is what plain users want — switching the OS-level default input in
/// System Settings → Sound will be picked up next recording (see §2.5 in
/// docs/HANDOFF.md).
///
/// Explicit device selection exists for Bluetooth headsets (AirPods etc.)
/// which don't always behave correctly as the system default — see §5.2.
export function InputDevicePicker({ disabled = false }: InputDevicePickerProps) {
  const { settings, updateSetting } = useSettings();
  const [devices, setDevices] = useState<AudioInputDevice[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const list = await ipc.listInputDevices();
      // Be defensive: tests / older sidecar builds may return non-array.
      setDevices(Array.isArray(list) ? list : []);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  // If the persisted device is no longer connected, surface it as a
  // disabled option so the user can see why their selection looks stale.
  const selected = settings.audio_input_device_id;
  const selectedMissing =
    selected !== 'default' && !devices.some((d) => d.id === selected);

  return (
    <div className="record-input-picker">
      <div className="record-input-picker__row">
        <select
          className="enum-select"
          value={selected}
          onChange={(e) => updateSetting('audio_input_device_id', e.target.value)}
          disabled={disabled || loading}
          aria-label="Microphone input device"
        >
          <option value="default">System default</option>
          {devices.map((d) => (
            <option key={d.id} value={d.id}>
              {d.name}
              {d.isDefault ? ' (default)' : ''}
            </option>
          ))}
          {selectedMissing && (
            <option key={selected} value={selected} disabled>
              (disconnected) {selected}
            </option>
          )}
        </select>

        {(() => {
          const dev = devices.find((d) => d.id === selected);
          if (dev?.isBluetooth) {
            return <span className="record-input-picker__badge">Bluetooth</span>;
          }
          return null;
        })()}

        <button
          type="button"
          className="record-input-picker__refresh"
          onClick={refresh}
          disabled={disabled || loading}
          aria-label="Refresh input device list"
          title="Refresh — pick up newly-plugged devices"
        >
          {loading ? 'Refreshing...' : 'Refresh'}
        </button>
      </div>

      {error && <p className="record-input-picker__error">Could not list devices: {error}</p>}
    </div>
  );
}
