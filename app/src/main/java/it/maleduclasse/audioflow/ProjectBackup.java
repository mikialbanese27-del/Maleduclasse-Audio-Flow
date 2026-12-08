package it.maleduclasse.audioflow;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.LinkedHashMap;
import java.util.Locale;
import java.util.Map;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;
import java.util.zip.ZipOutputStream;

final class ProjectBackup {
  private static final String FORMAT = "maleduclasse.backup";

  static void export(MobileStore store, File avatars, OutputStream output) throws Exception {
    if (output == null) throw new IOException("File non scrivibile");
    try (ZipOutputStream zip = new ZipOutputStream(output)) {
      zip.putNextEntry(new ZipEntry("cast.json"));
      CastBackup.export(store, avatars, zip);
      zip.closeEntry();
      JSONArray projects = new JSONArray();
      for (JSONObject project : store.projects()) {
        String pid = id(project.getString("project_id"));
        JSONArray lines = project.getJSONArray("lines");
        JSONArray takes = new JSONArray();
        for (int i = 0; i < lines.length(); i++) {
          String lid = id(lines.getJSONObject(i).getString("id"));
          JSONObject meta = store.takeMeta(pid, lid);
          JSONObject provisional = meta.optJSONObject("provisional");
          for (File file : store.takes(pid, lid)) {
            String name = file.getName();
            String takeId = MobileStore.id();
            String entry = "media/" + pid + "/" + lid + "/" + takeId + extension(name);
            zip.putNextEntry(new ZipEntry(entry));
            Files.copy(file.toPath(), zip);
            zip.closeEntry();
            takes.put(new JSONObject().put("id", takeId).put("line_id", lid).put("entry", entry)
                .put("name", name).put("preferred", name.equals(meta.optString("preferred")))
                .put("provisional", provisional != null && provisional.optBoolean(name)));
          }
        }
        projects.put(new JSONObject().put("project_id", pid).put("title", project.getString("title"))
            .put("script", project.optString("script")).put("lines", lines)
            .put("overrides", project.optJSONArray("overrides") == null ? new JSONArray() : project.getJSONArray("overrides"))
            .put("takes", takes));
      }
      JSONObject manifest = new JSONObject().put("format", FORMAT).put("version", 1).put("projects", projects);
      zip.putNextEntry(new ZipEntry("manifest.json"));
      zip.write(manifest.toString().getBytes(StandardCharsets.UTF_8));
      zip.closeEntry();
    }
  }

  static int restore(MobileStore store, File avatars, File cache, InputStream input) throws Exception {
    if (input == null) throw new IOException("File non leggibile");
    File file = File.createTempFile("maf-backup-", ".zip", cache);
    ArrayList<String> added = new ArrayList<>();
    try {
      Files.copy(input, file.toPath(), java.nio.file.StandardCopyOption.REPLACE_EXISTING);
      try (ZipFile zip = new ZipFile(file)) {
        if (zip.stream().map(ZipEntry::getName).distinct().count() != zip.size())
          throw new IOException("Il backup contiene file duplicati");
        byte[] manifestBytes = read(zip, "manifest.json", 32 * 1024 * 1024);
        JSONObject manifest = new JSONObject(new String(manifestBytes, StandardCharsets.UTF_8));
        if (!FORMAT.equals(manifest.optString("format")) || manifest.optInt("version") != 1)
          throw new IOException("Formato o versione del backup non supportati");
        JSONArray projects = manifest.getJSONArray("projects");
        byte[] cast = read(zip, "cast.json", 64 * 1024 * 1024);
        JSONObject backupCast = new JSONObject(new String(cast, StandardCharsets.UTF_8));
        JSONArray actors = backupCast.getJSONArray("actors"), characters = backupCast.getJSONArray("characters");
        for (int i = 0; i < projects.length(); i++) {
          JSONObject project = projects.getJSONObject(i);
          String source = id(project.getString("project_id"));
          String pid = MobileStore.id();
          added.add(pid);
          Map<String,String> lines = new LinkedHashMap<>();
          JSONArray importedLines = project.getJSONArray("lines");
          for (int j = 0; j < importedLines.length(); j++) {
            JSONObject line = importedLines.getJSONObject(j);
            String lid = id(line.getString("id"));
            String fresh = MobileStore.id();
            if (lines.putIfAbsent(lid, fresh) != null ||
                MobileStore.byId(characters, line.getString("character_id")) == null)
              throw new IOException("Battuta o personaggio non valido");
            line.getString("scene");
            line.getString("text");
            line.put("id", fresh).put("ordinal", j);
          }
          JSONArray overrides = project.getJSONArray("overrides");
          for (int j = 0; j < overrides.length(); j++) {
            JSONObject row = overrides.getJSONObject(j);
            if (MobileStore.byId(characters, row.getString("character_id")) == null ||
                MobileStore.byId(actors, row.getString("actor_id")) == null)
              throw new IOException("Assegnazione non valida");
          }
          JSONArray recordings = project.getJSONArray("takes");
          for (int j = 0; j < recordings.length(); j++) {
            JSONObject record = recordings.getJSONObject(j);
            String lid = id(record.getString("line_id"));
            String entry = record.getString("entry");
            String suffix = extension(entry);
            if (!entry.equals("media/" + source + "/" + lid + "/" + id(record.getString("id")) + suffix) ||
                !lines.containsKey(lid)) throw new IOException("Percorso della registrazione non valido");
            ZipEntry audio = zip.getEntry(entry);
            if (audio == null || audio.getSize() < 1 || audio.getSize() > 200000000)
              throw new IOException("Registrazione mancante o troppo grande");
            String fresh = lines.get(lid);
            File destination = new File(store.takeDir(pid, fresh), MobileStore.id() + suffix);
            try (InputStream stream = zip.getInputStream(audio)) {
              Files.copy(stream, destination.toPath());
            }
            if (record.optBoolean("preferred") || record.optInt("preferred") == 1)
              store.setPreferred(pid, fresh, destination.getName());
            if (record.optBoolean("provisional") || record.optInt("provisional") == 1)
              store.setProvisional(pid, fresh, destination.getName(), true);
          }
          if (project.getString("title").trim().isEmpty()) throw new IOException("Titolo mancante");
          project.getString("script");
          project.remove("takes");
          project.put("project_id", pid).put("revision", 0).put("dirty", true);
          store.saveProject(project);
        }
        try (InputStream castInput = new java.io.ByteArrayInputStream(cast)) {
          CastBackup.restore(store, avatars, castInput);
        }
        return added.size();
      }
    } catch (Exception error) {
      for (String pid : added) store.deletePermanently(pid);
      throw error;
    } finally {
      file.delete();
    }
  }

  private static byte[] read(ZipFile zip, String name, int maximum) throws IOException {
    ZipEntry entry = zip.getEntry(name);
    if (entry == null || entry.getSize() > maximum) throw new IOException(name + " mancante o troppo grande");
    try (InputStream input = zip.getInputStream(entry); ByteArrayOutputStream output = new ByteArrayOutputStream()) {
      byte[] buffer = new byte[8192];
      for (int length; (length = input.read(buffer)) != -1;) {
        if (output.size() + length > maximum) throw new IOException(name + " troppo grande");
        output.write(buffer, 0, length);
      }
      return output.toByteArray();
    }
  }

  private static String id(String value) throws IOException {
    if (!value.matches("[0-9a-f]{16}")) throw new IOException("ID backup non valido");
    return value;
  }

  private static String extension(String name) throws IOException {
    String suffix = name.substring(Math.max(0, name.lastIndexOf('.'))).toLowerCase(Locale.ROOT);
    if (!Arrays.asList(".wav", ".m4a", ".mp3", ".ogg", ".flac", ".aac").contains(suffix))
      throw new IOException("Formato audio non supportato");
    return suffix;
  }
}
