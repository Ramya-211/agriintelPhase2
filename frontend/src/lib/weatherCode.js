import { Cloud, CloudFog, CloudLightning, CloudRain, CloudSnow, CloudSun, Sun } from 'lucide-react';

/** WMO weather interpretation codes used by Open-Meteo -> label + icon. Unknown codes show no description rather than a guess. */
export function describeWeather(code) {
  if (code === null || code === undefined) return { label: '', icon: CloudSun };
  if (code === 0) return { label: 'Clear sky', icon: Sun };
  if (code <= 2) return { label: 'Partly cloudy', icon: CloudSun };
  if (code === 3) return { label: 'Overcast', icon: Cloud };
  if (code === 45 || code === 48) return { label: 'Fog', icon: CloudFog };
  if (code >= 51 && code <= 57) return { label: 'Drizzle', icon: CloudRain };
  if (code >= 61 && code <= 67) return { label: 'Rain', icon: CloudRain };
  if (code >= 71 && code <= 77) return { label: 'Snow', icon: CloudSnow };
  if (code >= 80 && code <= 82) return { label: 'Rain showers', icon: CloudRain };
  if (code >= 95) return { label: 'Thunderstorm', icon: CloudLightning };
  return { label: '', icon: CloudSun };
}
