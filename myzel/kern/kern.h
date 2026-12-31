// Urheber: Tristan Glas, (c) 2026
#pragma once
#include <cstdint>
#include <functional>
#ifdef _WIN32
#define EXPORT __declspec(dllexport)
#else
#define EXPORT __attribute__((visibility("default")))
#endif
// Parallele Schleife ueber [0,n) in Bloecken von mindestens korn
void par(int64_t n, int64_t korn, const std::function<void(int64_t, int64_t)>& f);
