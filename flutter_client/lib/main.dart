import 'package:flutter/material.dart';

import 'screens/connection_screen.dart';

void main() {
  runApp(const MegahardApp());
}

class MegahardApp extends StatelessWidget {
  const MegahardApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'Megahard Jukebox',
      theme: ThemeData(
        colorScheme: ColorScheme.fromSeed(seedColor: Colors.blue),
        useMaterial3: true,
      ),
      home: const ConnectionScreen(),
    );
  }
}
