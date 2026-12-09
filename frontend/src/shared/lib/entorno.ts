/**
 * Si la interfaz corre contra la API simulada (MSW) o contra el back end real.
 *
 * Solo decide que avisos se muestran: los datos se piden igual por HTTP en los
 * dos casos (CLAUDE.md, seccion 2).
 */
export const DATOS_SIMULADOS: boolean = import.meta.env.VITE_USE_MOCKS === "true";
