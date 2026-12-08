package it.maleduclasse.audioflow;

import android.util.Base64;
import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Iterator;
import java.util.LinkedHashMap;
import java.util.Map;

final class CastBackup {
  private static final String FORMAT = "maleduclasse.cast";
  private static final int MAX_BYTES = 64 * 1024 * 1024;

  static void export(MobileStore store, File avatars, OutputStream output) throws Exception {
    if (output == null) throw new IOException("File non scrivibile");
    JSONObject document = store.cast();
    JSONObject pictures = new JSONObject();
    JSONArray characters = document.getJSONArray("characters");
    for (int i = 0; i < characters.length(); i++) {
      String id = checkedId(characters.getJSONObject(i).getString("id"));
      File image = new File(avatars, id + ".png");
      if (image.isFile()) {
        pictures.put(id, Base64.encodeToString(Files.readAllBytes(image.toPath()), Base64.NO_WRAP));
      }
    }
    document.put("format", FORMAT);
    document.put("version", 1);
    document.put("avatars", pictures);
    output.write(document.toString().getBytes(StandardCharsets.UTF_8));
  }

  static void restore(MobileStore store, File avatars, InputStream input) throws Exception {
    if (input == null) throw new IOException("File non leggibile");
    ByteArrayOutputStream bytes = new ByteArrayOutputStream();
    byte[] buffer = new byte[8192];
    for (int size; (size = input.read(buffer)) != -1;) {
      if (bytes.size() + size > MAX_BYTES) throw new IOException("Il backup supera 64 MB");
      bytes.write(buffer, 0, size);
    }
    JSONObject document = new JSONObject(bytes.toString("UTF-8"));
    if (!FORMAT.equals(document.optString("format")) || document.optInt("version") != 1)
      throw new IOException("Formato o versione del backup non supportati");
    JSONObject merged = store.cast();
    JSONArray actors = merged.getJSONArray("actors");
    JSONArray characters = merged.getJSONArray("characters");
    merge(actors, document.getJSONArray("actors"), null);
    JSONArray incoming = document.getJSONArray("characters");
    merge(characters, incoming, actors);
    Map<File, byte[]> media = new LinkedHashMap<>();
    JSONObject pictures = document.getJSONObject("avatars");
    for (Iterator<String> keys = pictures.keys(); keys.hasNext();) {
      String id = checkedId(keys.next());
      if (MobileStore.byId(incoming, id) == null) throw new IOException("Immagine senza personaggio");
      byte[] content = Base64.decode(pictures.getString(id), Base64.DEFAULT);
      if (content.length > 1500000 || !validImage(content)) {
        throw new IOException("Immagine non valida");
      }
      File image = new File(avatars, id + ".png");
      if (image.isFile()) {
        if (!Arrays.equals(content, Files.readAllBytes(image.toPath())))
          throw new IOException("Immagine diversa per " + id);
      } else {
        media.put(image, content);
      }
    }
    ArrayList<File> created = new ArrayList<>();
    try {
      avatars.mkdirs();
      for (Map.Entry<File, byte[]> entry : media.entrySet()) {
        File image = entry.getKey();
        if (!image.createNewFile()) throw new IOException("Immagine già esistente");
        created.add(image);
        try (FileOutputStream out = new FileOutputStream(image)) {
          out.write(entry.getValue());
          out.getFD().sync();
        }
      }
      store.saveCast(merged);
    } catch (Exception error) {
      for (File file : created) file.delete();
      throw error;
    }
  }

  private static boolean validImage(byte[] content) {
    android.graphics.BitmapFactory.Options options = new android.graphics.BitmapFactory.Options();
    options.inJustDecodeBounds = true;
    android.graphics.BitmapFactory.decodeByteArray(content, 0, content.length, options);
    return options.outWidth > 0 && options.outHeight > 0;
  }

  private static String checkedId(String id) throws IOException {
    if (!id.matches("[0-9a-f]{16}")) throw new IOException("ID cast non valido");
    return id;
  }

  private static void merge(JSONArray target, JSONArray imported, JSONArray actors) throws Exception {
    for (int i = 0; i < imported.length(); i++) {
      JSONObject row = imported.getJSONObject(i);
      String id = checkedId(row.getString("id"));
      String name = row.getString("name").trim();
      if (name.isEmpty() || name.length() > 160) throw new IOException("Nome cast non valido");
      JSONObject existing = MobileStore.byId(target, id);
      JSONObject named = MobileStore.byName(target, name);
      String actor = actors == null || row.isNull("actor_id") ? "" : row.getString("actor_id");
      if (!actor.isEmpty() && MobileStore.byId(actors, actor) == null)
        throw new IOException("Doppiatore mancante per " + name);
      if ((named != null && !id.equals(named.getString("id"))) ||
          (existing != null && (!name.equals(existing.getString("name")) ||
             !actor.equals(existing.isNull("actor_id") ? "" : existing.optString("actor_id")))))
        throw new IOException("Conflitto nel cast: " + name);
      if (existing == null) {
        JSONObject clean = new JSONObject().put("id", id).put("name", name);
        if (actors != null) clean.put("actor_id", actor.isEmpty() ? JSONObject.NULL : actor);
        target.put(clean);
      }
    }
  }
}
