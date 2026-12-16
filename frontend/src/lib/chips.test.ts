import { describe, expect, it } from 'vitest';
import { chipFamily } from './chips';

describe('chipFamily', () => {
  it('определяет семейство по маркировке', () => {
    expect(chipFamily('5CGXFC5C6F27C7')).toBe('Cyclone V');
    expect(chipFamily('ep3c25f324c8')).toBe('Cyclone III');
    expect(chipFamily('EP4CE22F17C6')).toBe('Cyclone IV E');
  });
  it('неизвестное — null', () => {
    expect(chipFamily('XC7A35T')).toBeNull();
    expect(chipFamily('')).toBeNull();
  });
});
