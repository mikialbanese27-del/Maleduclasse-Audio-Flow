package it.maleduclasse.audioflow;

import java.text.Normalizer;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.regex.Pattern;

final class ScriptSearch {
  private static final Pattern MARKS = Pattern.compile("\\p{M}+");
  private static final Pattern SPACE = Pattern.compile("\\s+", Pattern.UNICODE_CHARACTER_CLASS);
  private final List<Line> lines = new ArrayList<>();

  ScriptSearch(String text) {
    int start = 0;
    for (int row = 1; start < text.length(); row++) {
      int end = text.indexOf('\n', start);
      if (end < 0) end = text.length();
      String original = text.substring(start, end).trim();
      if (!original.isEmpty()) lines.add(new Line(row, start, end, original));
      start = end + 1;
    }
  }

  private static String comparable(String text) {
    return MARKS.matcher(Normalizer.normalize(text.toLowerCase(Locale.ROOT), Normalizer.Form.NFD)).replaceAll("");
  }

  List<Match> find(String query) {
    List<Match> found = new ArrayList<>();
    String cleaned = comparable(query).trim();
    if (cleaned.isEmpty()) return found;
    String[] terms = SPACE.split(cleaned);
    for (Line line : lines) {
      boolean matches = true;
      for (String term : terms) {
        if (!line.folded.contains(term)) {
          matches = false;
          break;
        }
      }
      if (!matches) continue;
      int start = Math.max(0, line.folded.indexOf(terms[0]) - 48);
      start = Math.min(start, line.original.length());
      int end = Math.min(start + 150, line.original.length());
      String snippet = (start > 0 ? "…" : "") + line.original.substring(start, end)
          + (end < line.original.length() ? "…" : "");
      found.add(new Match(line.row, line.start, line.end, snippet));
    }
    return found;
  }

  private static final class Line {
    final int row, start, end;
    final String original, folded;

    Line(int row, int start, int end, String original) {
      this.row = row;
      this.start = start;
      this.end = end;
      this.original = original;
      this.folded = comparable(original);
    }
  }

  static final class Match {
    final int row, start, end;
    final String snippet;

    Match(int row, int start, int end, String snippet) {
      this.row = row;
      this.start = start;
      this.end = end;
      this.snippet = snippet;
    }
  }
}
