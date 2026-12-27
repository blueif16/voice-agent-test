import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import path from 'path';
import {defineConfig} from 'vite';

export default defineConfig(() => {
  return {
    plugins: [react(), tailwindcss()],
    resolve: {
      alias: {
        '@': path.resolve(__dirname, '.'),
      },
    },
    server: {
      // HMR está desactivado en AI Studio mediante la variable de entorno DISABLE_HMR.
      // No modificarâla vigilancia de archivos está desactivada para evitar parpadeos durante las ediciones del agente.
      hmr: process.env.DISABLE_HMR !== 'true',
      // Desactiva la vigilancia de archivos cuando DISABLE_HMR es true para ahorrar CPU durante las ediciones del agente.
      watch: process.env.DISABLE_HMR === 'true' ? null : {},
    },
  };
});
