# Audac R2 Home Assistant Integration

Custom Home Assistant integration for the Audac R2 Multi-Zone Audio Matrix.

## Features

- **8 Zone Control**: Each zone appears as a media_player entity
- **Volume Control**: Set volume (0-100%), volume up/down (3dB steps)
- **Mute Control**: Mute/unmute individual zones
- **Source Selection**: Switch between 18 inputs (analog, digital, priority, test signals)
- **Real-time Updates**: Bidirectional state synchronization (HA ↔ R2)
- **Paging Services**: Manual paging control for voice integration
- **Auto-Reconnect**: Automatic reconnection with exponential backoff
- **Optional Auto-Save**: Persist settings to device memory

## Requirements

- Home Assistant 2023.1 or newer
- Audac R2 device with firmware 4.20+ (Webserver 4.30+ recommended)
- Network connectivity between HA and R2

## Installation

### Manual Installation

1. Copy the `custom_components/audac_r2/` directory to your Home Assistant `config/custom_components/` directory:

   ```
   config/
   └── custom_components/
       └── audac_r2/
           ├── __init__.py
           ├── audac_client.py
           ├── config_flow.py
           ├── const.py
           ├── manifest.json
           ├── media_player.py
           ├── services.yaml
           ├── strings.json
           └── translations/
               └── en.json
   ```

2. Restart Home Assistant

3. Add the integration:
   - Go to **Settings → Devices & Services**
   - Click **Add Integration**
   - Search for "Audac R2"
   - Follow the configuration steps

### Configuration

During setup, you'll be asked for:

- **IP Address**: R2 device IP (e.g., `192.168.1.100`)
- **Port**: TCP port (default: `5001`)
- **Device Address**: R2 device address (default: `R001`)
- **Auto-save settings**: Enable automatic SAVE command (default: `false`)
- **Save interval**: Seconds to wait before auto-save (default: `300`)

## Testing Checklist

### Initial Setup Test

- [ ] Integration loads without errors (check logs: `grep audac_r2 home-assistant.log`)
- [ ] Connection established to R2 device
- [ ] 8 zone entities appear: `media_player.audac_r2_zone_1` to `media_player.audac_r2_zone_8`

### Volume Control Test

- [ ] **HA → R2**: Set volume via HA UI → verify on R2 front panel
- [ ] **R2 → HA**: Change volume on R2 front panel → verify HA updates
- [ ] **Volume Up/Down**: Use step buttons in HA → verify 3dB steps
- [ ] **Volume Range**: Test 0% (silent), 50% (mid), 100% (max)

### Mute Control Test

- [ ] **HA → R2**: Mute via HA → verify R2 mute indicator
- [ ] **R2 → HA**: Mute on R2 front panel → verify HA shows muted
- [ ] **State**: Muted zones show "Paused" state

### Source Selection Test

- [ ] **HA → R2**: Select different input → verify R2 routing
- [ ] **R2 → HA**: Change input on R2 → verify HA shows correct source
- [ ] **Source List**: Verify all 18 inputs appear in dropdown

### Services Test (Developer Tools → Services)

#### start_paging Service

```yaml
service: audac_r2.start_paging
data:
  zones: [1, 2, 3]
  priority: 1
  pi_port: 1
  global_flag: false
```

- [ ] Paging starts on selected zones
- [ ] Audio from priority input audible

#### stop_paging Service

```yaml
service: audac_r2.stop_paging
```

- [ ] Paging stops
- [ ] Normal audio resumes

#### save_settings Service

```yaml
service: audac_r2.save_settings
```

- [ ] Settings saved (check R2 logs)
- [ ] Settings persist after R2 power cycle

### Stability Test

- [ ] **Long-running**: Leave connected for 24h → verify no disconnects
- [ ] **Reconnect**: Disconnect R2 network cable → reconnect → verify auto-reconnect
- [ ] **Multiple zones**: Control multiple zones simultaneously → no conflicts
- [ ] **Logs**: Check `home-assistant.log` for errors or warnings

### VU-Broadcast Parsing Test

- [ ] No parsing errors in logs (`grep "Failed to parse" home-assistant.log`)
- [ ] No duplicate updates (`grep "deduplicate" home-assistant.log`)
- [ ] Volume updates process correctly despite VU meter stream

## Troubleshooting

### Integration fails to load

**Check logs:**
```bash
grep "audac_r2" home-assistant.log
```

**Common issues:**
- R2 device not reachable (check network, firewall)
- Port 5001 blocked or used by another application
- Device address mismatch (verify R2 configuration)

### Connection timeouts

- Verify R2 IP address is correct
- Check network connectivity: `ping <R2_IP>`
- Verify port 5001 is open: `telnet <R2_IP> 5001`
- Check R2 socket limit (max 5 concurrent connections in firmware 4.30)

### State updates not working

- Check HA logs for parsing errors
- Verify VU-Broadcast is enabled on R2
- Test with R2 System Manager (should see real-time updates)

### Volume/Mute/Routing not syncing

- R2 → HA updates require VU-Broadcast enabled
- Check network latency (should be < 100ms)
- Verify no other application is blocking R2 responses

### Services not appearing

- Verify integration loaded successfully
- Restart Home Assistant
- Check `services.yaml` exists in integration directory

## Voice Integration (Future)

The R2 supports automatic priority input detection for voice integration:

1. Connect voice output (e.g., Claude whole-house audio) to R2 **Input 12** (Priority 1) or **Input 13** (Priority 2)
2. Configure priority input on R2 (via System Manager or front panel)
3. When voice signal detected, R2 automatically:
   - Interrupts current audio
   - Switches to priority input
   - Fades back after signal ends (2-second fade in firmware 4.20+)

**Manual paging** via `audac_r2.start_paging` service can be used for TTS announcements where HA controls timing.

## Technical Details

### Protocol

- **Connection**: TCP/IP on port 5001
- **Protocol**: Custom Audac protocol with VU-Broadcast stream
- **Commands**: `#|destination|source|command|argument|checksum|\r\n`
- **Checksum**: Using 'U' (undefined, always accepted)

### Volume Mapping

- **HA**: 0.0 (silent) to 1.0 (max)
- **R2**: 0 (max) to 150 (-150dB, min) - **inverted scale**

### Critical Implementation Details

- **VU-Broadcast Handling**: R2 sends constant volume meter updates that can embed command responses
- **Routing Format**: `000^002` (two values, second is input number)
- **Reconnection**: Exponential backoff (5, 10, 20, 40, 80 seconds)
- **Auto-Save**: Optional, debounced to prevent flash wear

## Credits

- **Protocol Implementation**: Based on [Stefan Ternier's npm-audac-r2-client](https://github.com/slyoldfox/audac-r2-client)
- **VU-Broadcast Parsing**: Inspired by Stefan's line-by-line filtering approach

## License

This project is licensed under the MIT License.

## Support

For issues, questions, or contributions, please visit:
- **GitHub**: [github.com/dnhrdt/audac-r2-integration](https://github.com/dnhrdt/audac-r2-integration)
- **Issues**: [github.com/dnhrdt/audac-r2-integration/issues](https://github.com/dnhrdt/audac-r2-integration/issues)

## Version

Current version: **0.1.0** (Initial development release)

---

**Status**: Initial development release — ready for testing with physical R2 hardware.
