// Fiche enseignant : attente de la lecture OCR lancée depuis la fiche (partagée par fiche.js et fiche_viewer.js).
import { api } from "../core.js";

// attend la fin du traitement OCR en cours (lecture des pièces du dossier), 10 minutes au plus.
// Renvoie true si la lecture est finie, false si le délai est dépassé (la lecture continue alors en arrière-plan).
export const STILL_READING = "La lecture prend plus de temps que prévu : elle continue en arrière-plan. Revenez sur cette fiche "
  + "un peu plus tard ou suivez-la dans l'onglet Traitement OCR.";
export async function waitJob(maxS = 600, onJob = null) {
  let failures = 0;
  for (let i = 0; i < maxS; i++) {
    await new Promise((res) => setTimeout(res, 1000));
    let j = null;
    try { j = await api("/jobs/current", { timeout: 30000 }); failures = 0; }
    catch (e) { if (++failures >= 30) throw e; continue; }   // serveur muet 30 s de suite : on le dit
    const job = j && (j.job || j);
    if (onJob && job && job.state) onJob(job);
    if (!job || !job.state || !["en cours", "en attente"].includes(job.state)) return true;
  }
  return false;
}
