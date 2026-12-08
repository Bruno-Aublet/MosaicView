#pragma once

// Première page d'un EPUB : copie fidèle de archive_names.epub_reading_order
// (ordre de lecture du livre), dont la DLL ne garde que la première image.
// Les expressions régulières de MosaicView sont reproduites à la main, avec
// les mêmes règles de Python (\s, \w, \b, recherche gloutonne ou paresseuse),
// pour trouver exactement les mêmes chemins.

#include <cstdint>
#include <functional>
#include <string>
#include <vector>

namespace mv {

// Lecture d'un membre de l'EPUB désigné par son nom
enum class MemberRead {
    Ok,           // octets lus
    Missing,      // aucun membre de ce nom : texte vide pour MosaicView
    Failed,       // MosaicView lèverait une erreur : ordre des noms
    Unsupported,  // MosaicView le lit, pas la DLL : pas de miniature
};
using ReadMember = std::function<MemberRead(const std::u32string& name, std::vector<std::uint8_t>& data)>;

// Nom de la première page de l'EPUB parmi `images` (noms des images de
// l'archive, dans l'ordre de l'archive, homonymes compris). false si la DLL
// ne peut pas trouver la même page que MosaicView, ou si `images` est vide.
bool epub_first_page(const std::vector<std::u32string>& images, const ReadMember& read,
                     std::u32string& first);

// Adresses des images de `text`, ajoutées à `found` : le motif des balises
// d'images d'epub_reading_order, que mobi_book reprend pour les livres AZW3
// (re.findall(r'<(?:\w+:)?(?:img|image)\b[^>]*?\b(?:src|xlink:href|href)\s*=\s*["\']([^"\']+)["\']')).
// `work` : étapes d'analyse déjà faites, augmentées de celles-ci ; false
// au-delà de `max_work` (résultat incomplet).
bool image_sources(const std::u32string& text, std::uint64_t& work, std::uint64_t max_work,
                   std::vector<std::u32string>& found);

}  // namespace mv
