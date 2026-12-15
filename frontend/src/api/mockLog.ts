import type { LogLine } from './types';
/** Общая часть вывода quartus_pgm — печатается по строке во время прошивки */
export const LOG_PROGRESS: LogLine[] = [
  { text: 'Info: Running Quartus Prime Programmer', tone: 'muted' },
  {
    text: 'Info: Command: quartus_pgm -c "USB-Blaster [порт]" -m JTAG -o "p;lab1_top.sof"',
    tone: 'default',
  },
  { text: 'Info (213045): Using programming cable "USB-Blaster [порт]"', tone: 'muted' },
  {
    text: 'Info (213011): Using programming file lab1_top.sof with checksum [checksum] for device 5CGXFC5C6F27@1',
    tone: 'muted',
  },
  { text: 'Info (209060): Started Programmer operation at [время]', tone: 'muted' },
  { text: 'Info (209016): Configuring device index 1', tone: 'default' },
  { text: 'Info (209017): Device 1 contains JTAG ID code [JTAG ID]', tone: 'muted' },
];

export const LOG_SUCCESS: LogLine[] = [
  { text: 'Info (209007): Configuration succeeded -- 1 device(s) configured', tone: 'success' },
  { text: 'Info (209011): Successfully performed operation(s)', tone: 'success' },
  {
    text: 'Info: Quartus Prime Programmer was successful. 0 errors, 0 warnings',
    tone: 'success',
  },
];

export const LOG_ERROR: LogLine[] = [
  { text: 'Error (209053): Unexpected JTAG ID code [JTAG ID] for device 1', tone: 'error' },
  { text: 'Error (209012): Operation failed', tone: 'error' },
  { text: 'Error: Quartus Prime Programmer was unsuccessful. 2 errors, 0 warnings', tone: 'error' },
];
